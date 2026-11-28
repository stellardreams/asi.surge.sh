#!/usr/bin/env python3
"""
test/test_lamport_swarm.py
Automated test suite verifying Leslie Lamport's Logical Clock invariants
and deep-space AMU swarm consensus specifications.

Conforms to:
  Specification: docs/specifications/lamport_amu_consensus_spec.md
  Spec ID: SPEC-AMU-LAMPORT-2026-01

Covers:
  1. Clock Monotonicity (a -> b implies L(a) < L(b))
  2. Total Order Consistency across distributed nodes despite out-of-order arrival
  3. Deterministic Tie-Breaking on concurrent events (L(a) == L(b))
  4. Partition Tolerance & Deep-Space Delay Recovery
  5. Simulation Lifecycle & Scenario Invariants
"""

import os
import random
import sys
import unittest

# Ensure repo root is in python path
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from scripts.simulate_lamport_swarm import (
    AMUNode,
    DeepSpaceNetwork,
    Event,
    EventType,
    LamportClock,
    LamportSwarmSimulator,
    Packet,
)


class TestLamportClockBasics(unittest.TestCase):
    """Test primitive Lamport clock arithmetic and state transitions."""

    def test_clock_initialization(self) -> None:
        clock = LamportClock()
        self.assertEqual(clock.value, 0)

        custom_clock = LamportClock(initial_value=42)
        self.assertEqual(custom_clock.value, 42)

    def test_clock_tick(self) -> None:
        clock = LamportClock()
        self.assertEqual(clock.tick(), 1)
        self.assertEqual(clock.tick(), 2)
        self.assertEqual(clock.tick(), 3)
        self.assertEqual(clock.value, 3)

    def test_clock_update_with_smaller_or_equal_time(self) -> None:
        # If received timestamp <= local clock, clock advances by 1 from local
        clock = LamportClock(initial_value=10)
        new_val = clock.update(received_time=5)
        self.assertEqual(new_val, 11)
        self.assertEqual(clock.value, 11)

        new_val_equal = clock.update(received_time=11)
        self.assertEqual(new_val_equal, 12)
        self.assertEqual(clock.value, 12)

    def test_clock_update_with_greater_time(self) -> None:
        # If received timestamp > local clock, clock jumps to received_time + 1
        clock = LamportClock(initial_value=5)
        new_val = clock.update(received_time=25)
        self.assertEqual(new_val, 26)
        self.assertEqual(clock.value, 26)

    def test_clock_reset(self) -> None:
        clock = LamportClock(initial_value=50)
        clock.reset(100)
        self.assertEqual(clock.value, 100)


class TestClockMonotonicity(unittest.TestCase):
    """
    Invariant 1: Clock Monotonicity
    For any events a and b: a -> b implies L(a) < L(b).
    """

    def setUp(self) -> None:
        self.node_a = AMUNode(node_id="AMU-01", name="Mars Station", orbital_radius_au=1.52)
        self.node_b = AMUNode(node_id="AMU-02", name="Ceres Station", orbital_radius_au=2.77)
        self.node_c = AMUNode(node_id="AMU-03", name="Vesta Relayer", orbital_radius_au=2.36)

    def test_local_event_chain_monotonicity(self) -> None:
        """Successive local events on the same node must strictly increment logical time."""
        events = []
        for i in range(10):
            ev = self.node_a.record_local_event(
                event_type=EventType.TRANSACTION,
                physical_time=float(i * 100),
                payload={"step": i},
            )
            events.append(ev)

        for i in range(1, len(events)):
            prev_ev = events[i - 1]
            curr_ev = events[i]
            self.assertLess(
                prev_ev.logical_time,
                curr_ev.logical_time,
                f"Clock failed monotonicity: {prev_ev.logical_time} not < {curr_ev.logical_time}",
            )
            self.assertEqual(curr_ev.logical_time, prev_ev.logical_time + 1)
            self.assertEqual(curr_ev.seq, prev_ev.seq + 1)

    def test_message_send_receive_monotonicity(self) -> None:
        """Receipt event logical time must strictly exceed the send event logical time."""
        send_ev, packet = self.node_a.prepare_message(
            receiver_id="AMU-02",
            event_type=EventType.TRANSACTION,
            physical_time=100.0,
            payload={"resource": "XENON_FUEL", "units": 500},
            propagation_delay_sec=720.0,
        )
        self.assertEqual(send_ev.logical_time, 1)
        self.assertEqual(packet.logical_timestamp, 1)

        recv_l, delivered_ev = self.node_b.receive_packet(
            packet=packet,
            arrival_physical_time=820.0,
        )
        self.assertEqual(recv_l, 2)
        self.assertLess(
            send_ev.logical_time,
            recv_l,
            "Receipt logical time must be strictly greater than send logical time",
        )
        self.assertEqual(delivered_ev.event_id, send_ev.event_id)

    def test_multi_hop_causal_chain(self) -> None:
        """
        Transitive causality: a -> b -> c implies L(a) < L(b) < L(c).
        AMU-01 sends to AMU-02; AMU-02 receives and sends to AMU-03.
        """
        # Node A creates event a and sends to B
        ev_a, pkt_ab = self.node_a.prepare_message(
            receiver_id="AMU-02",
            event_type=EventType.TRANSACTION,
            physical_time=100.0,
        )

        # Node B receives packet from A
        l_b_recv, _ = self.node_b.receive_packet(pkt_ab, arrival_physical_time=850.0)

        # Node B prepares message to C
        ev_b, pkt_bc = self.node_b.prepare_message(
            receiver_id="AMU-03",
            event_type=EventType.TRANSACTION,
            physical_time=900.0,
        )

        # Node C receives packet from B
        l_c_recv, _ = self.node_c.receive_packet(pkt_bc, arrival_physical_time=1650.0)

        self.assertLess(ev_a.logical_time, l_b_recv)
        self.assertLess(l_b_recv, ev_b.logical_time)
        self.assertLess(ev_b.logical_time, l_c_recv)

    def test_end_to_end_simulator_monotonicity(self) -> None:
        """Run full scenario and check simulator's verify_clock_monotonicity()."""
        sim = LamportSwarmSimulator(num_nodes=5, seed=123)
        sim.run_scenario(duration_hours=6.0)
        passed, msg = sim.verify_clock_monotonicity()
        self.assertTrue(passed, f"Simulator monotonicity failed: {msg}")


class TestTotalOrderConsistency(unittest.TestCase):
    """
    Invariant 2: Total Order Consistency
    Strict total ordering (L(e), node_id, seq) ensures identical replicated
    logs across all nodes regardless of out-of-order network arrival.
    """

    def setUp(self) -> None:
        self.node_a = AMUNode(node_id="AMU-01", name="Mars", orbital_radius_au=1.52)
        self.node_b = AMUNode(node_id="AMU-02", name="Ceres", orbital_radius_au=2.77)
        self.dest_node = AMUNode(node_id="AMU-03", name="Vesta", orbital_radius_au=2.36)

    def test_out_of_order_message_arrival_convergence(self) -> None:
        """
        Simulate two messages where physical arrival order is opposite to causal order.
        Message 1 sent at t=100 with L=1 (OWLT = 40 min = 2400s -> arrives t=2500)
        Message 2 sent at t=1000 with L=2 (OWLT = 12 min = 720s -> arrives t=1720)
        Dest receives Message 2 BEFORE Message 1 physically.
        Canonical total causal order on dest must still place Message 1 before Message 2.
        """
        # Node A creates ev1 (L=1)
        ev1, pkt1 = self.node_a.prepare_message(
            receiver_id="AMU-03",
            event_type=EventType.TRANSACTION,
            physical_time=100.0,
            payload={"action": "FIRST_CAUSAL_EVENT"},
            propagation_delay_sec=2400.0,
        )

        # Node A creates ev2 (L=2)
        ev2, pkt2 = self.node_a.prepare_message(
            receiver_id="AMU-03",
            event_type=EventType.TRANSACTION,
            physical_time=1000.0,
            payload={"action": "SECOND_CAUSAL_EVENT"},
            propagation_delay_sec=720.0,
        )

        self.assertEqual(ev1.logical_time, 1)
        self.assertEqual(ev2.logical_time, 2)
        self.assertGreater(pkt1.arrival_physical_time, pkt2.arrival_physical_time)

        # Dest receives pkt2 first (physical time 1720s)
        self.dest_node.receive_packet(pkt2, pkt2.arrival_physical_time)
        # Dest receives pkt1 second (physical time 2500s)
        self.dest_node.receive_packet(pkt1, pkt1.arrival_physical_time)

        # Physical arrival log was [pkt2, pkt1]
        self.assertEqual(
            [e.event_id for e in self.dest_node.delivered_events],
            [ev2.event_id, ev1.event_id],
        )

        # But canonical total causal ordering must sort to [ev1, ev2]
        total_order = self.dest_node.get_total_causal_order()
        self.assertEqual(
            [e.event_id for e in total_order],
            [ev1.event_id, ev2.event_id],
            "Out-of-order arrival must be reordered correctly by canonical total order",
        )

    def test_multi_node_cross_log_convergence(self) -> None:
        """
        Multiple nodes receive packets in radically different orders.
        After receiving all events, every node's get_total_causal_order()
        must produce identical event orderings.
        """
        sim = LamportSwarmSimulator(num_nodes=4, seed=999)
        # Broadcast packets from different nodes
        pkts1 = sim.broadcast_packet("AMU-01", EventType.TRANSACTION, {"tx": 1})
        pkts2 = sim.broadcast_packet("AMU-02", EventType.SENTRY_ALERT, {"hazard": "ASTEROID"})
        pkts3 = sim.broadcast_packet("AMU-03", EventType.REPLICATION, {"sync": "TELEMETRY"})

        # Run simulation until all packets arrive
        sim.run_until(3600.0 * 3.0)

        passed, msg = sim.verify_convergence()
        self.assertTrue(passed, f"Convergence verification failed: {msg}")

        # Ensure all nodes that received all 3 events have identical total order logs
        event_sequences = []
        for nid, node in sim.nodes.items():
            total_ordered = node.get_total_causal_order()
            event_sequences.append([e.event_id for e in total_ordered])

        # All logs must match the first node's log
        first_seq = event_sequences[0]
        for seq in event_sequences[1:]:
            self.assertEqual(first_seq, seq, "All nodes must achieve identical total order logs")


class TestDeterministicTieBreaking(unittest.TestCase):
    """
    Invariant 3: Deterministic Tie-Breaking
    Concurrent events a || b with identical logical timestamps L(a) == L(b)
    must break ties strictly and deterministically by (node_id, seq).
    """

    def test_concurrent_same_logical_timestamp_different_nodes(self) -> None:
        """
        Two nodes independently generate events with L=1.
        Evaluation: 'AMU-01' < 'AMU-02' < 'SENTRY-01' lexicographically.
        """
        ev_amu01 = Event(logical_time=1, node_id="AMU-01", seq=1, event_type=EventType.TRANSACTION)
        ev_amu02 = Event(logical_time=1, node_id="AMU-02", seq=1, event_type=EventType.TRANSACTION)
        ev_sentry = Event(logical_time=1, node_id="SENTRY-01", seq=1, event_type=EventType.SENTRY_ALERT)

        self.assertLess(ev_amu01, ev_amu02)
        self.assertLess(ev_amu02, ev_sentry)
        self.assertLess(ev_amu01, ev_sentry)

        shuffled = [ev_sentry, ev_amu01, ev_amu02]
        sorted_events = sorted(shuffled)
        self.assertEqual(
            [e.node_id for e in sorted_events],
            ["AMU-01", "AMU-02", "SENTRY-01"],
            "Concurrent events with identical L must sort lexicographically by node_id",
        )

    def test_same_node_tie_breaking_by_sequence(self) -> None:
        """
        If two events somehow have identical L and node_id, sequence counter breaks tie.
        """
        ev_seq1 = Event(logical_time=5, node_id="AMU-01", seq=1)
        ev_seq2 = Event(logical_time=5, node_id="AMU-01", seq=2)

        self.assertLess(ev_seq1, ev_seq2)
        self.assertEqual(sorted([ev_seq2, ev_seq1]), [ev_seq1, ev_seq2])

    def test_determinism_under_random_permutations(self) -> None:
        """
        Ensure sorting a pool of 20 concurrent/non-concurrent events is 100% deterministic
        across 50 random shuffles.
        """
        node_ids = ["AMU-01", "AMU-02", "AMU-03", "AMU-04", "SENTRY-01"]
        events = []
        for i in range(20):
            events.append(
                Event(
                    logical_time=random.randint(1, 5),
                    node_id=random.choice(node_ids),
                    seq=i,
                    event_type=EventType.TRANSACTION,
                )
            )

        canonical_sort = sorted(events)
        for _ in range(50):
            permuted = list(events)
            random.shuffle(permuted)
            self.assertEqual(
                sorted(permuted),
                canonical_sort,
                "Canonical sort order must be invariant under input permutations",
            )


class TestPartitionToleranceAndRecovery(unittest.TestCase):
    """
    Invariant 4: Partition Tolerance & Deep-Space Delay Recovery
    Nodes isolated by planetary occultation continue local operations;
    upon reconnection, maximum-clock updates pull lagging clocks forward without causal violation.
    """

    def setUp(self) -> None:
        self.net = DeepSpaceNetwork(min_owlt_min=12.0, max_owlt_min=40.0)
        self.node_mars = AMUNode("AMU-01", "Mars Base", 1.52)
        self.node_ceres = AMUNode("AMU-02", "Ceres Outpost", 2.77)

    def test_link_partition_and_packet_drop(self) -> None:
        """Simulate packet drop when link is partitioned."""
        self.net.partition_link("AMU-01", "AMU-02")
        self.assertTrue(self.net.is_partitioned("AMU-01", "AMU-02"))
        self.assertTrue(self.net.is_partitioned("AMU-02", "AMU-01"))

        sim = LamportSwarmSimulator(num_nodes=3, seed=42)
        sim.network.partition_link("AMU-01", "AMU-02")

        # Send packet during partition
        sim.send_packet("AMU-01", "AMU-02", EventType.TRANSACTION, {"data": "PARTITIONED"})
        sim.run_until(3600.0)

        self.assertEqual(len(sim.dropped_packets), 1)
        self.assertEqual(len(sim.delivered_packets), 0)
        self.assertTrue(sim.dropped_packets[0].dropped)

    def test_independent_clock_advancement_during_partition(self) -> None:
        """
        Isolated nodes advance their local clocks independently.
        Mars advances by 10 events (L=10). Ceres advances by 3 events (L=3).
        """
        for i in range(10):
            self.node_mars.record_local_event(EventType.TRANSACTION, physical_time=float(i * 10))

        for j in range(3):
            self.node_ceres.record_local_event(EventType.REPLICATION, physical_time=float(j * 10))

        self.assertEqual(self.node_mars.clock.value, 10)
        self.assertEqual(self.node_ceres.clock.value, 3)

    def test_partition_healing_and_clock_resync(self) -> None:
        """
        After healing, Mars (L=10) sends a message to Ceres (L=3).
        Ceres must update its clock to max(3, 10) + 1 = 11.
        """
        for _ in range(10):
            self.node_mars.record_local_event(EventType.TRANSACTION, physical_time=100.0)

        for _ in range(3):
            self.node_ceres.record_local_event(EventType.TRANSACTION, physical_time=100.0)

        # Mars prepares message with timestamp L=11
        _, pkt = self.node_mars.prepare_message(
            receiver_id="AMU-02",
            event_type=EventType.REPLICATION,
            physical_time=200.0,
            payload={"sync": "POST_OCCULTATION_RESYNC"},
        )
        self.assertEqual(pkt.logical_timestamp, 11)

        # Ceres receives message
        new_ceres_clock, delivered_ev = self.node_ceres.receive_packet(pkt, 1000.0)

        # Ceres clock must be max(3, 11) + 1 = 12
        self.assertEqual(new_ceres_clock, 12)
        self.assertEqual(self.node_ceres.clock.value, 12)
        self.assertIn(delivered_ev.event_id, self.node_ceres.delivered_event_ids)

    def test_causal_log_integrity_post_healing(self) -> None:
        """
        Verify that after partition healing and resync, the total causal order
        retains full causal consistency without corrupting prior events.
        """
        # Node A creates evA1 (L=1)
        evA1 = self.node_mars.record_local_event(EventType.TRANSACTION, physical_time=10.0)
        # Node B creates evB1 (L=1)
        evB1 = self.node_ceres.record_local_event(EventType.TRANSACTION, physical_time=20.0)

        # Node A sends to Node B (L=2)
        _, pktA = self.node_mars.prepare_message(
            receiver_id="AMU-02",
            event_type=EventType.TRANSACTION,
            physical_time=50.0,
        )
        # Node B receives pktA: B clock becomes max(1, 2) + 1 = 3
        self.node_ceres.receive_packet(pktA, 800.0)

        # Node B creates local event evB2 (L=4)
        evB2 = self.node_ceres.record_local_event(EventType.TRANSACTION, physical_time=850.0)

        ceres_ordered = self.node_ceres.get_total_causal_order()
        # Verify L values in order
        l_values = [e.logical_time for e in ceres_ordered]
        self.assertEqual(l_values, sorted(l_values))
        # Ensure pktA's event is present
        self.assertIn(pktA.event.event_id, [e.event_id for e in ceres_ordered])


class TestDeepSpaceDelayAndEventTaxonomy(unittest.TestCase):
    """
    Verify network constraints and event taxonomy per SPEC-AMU-LAMPORT-2026-01.
    """

    def test_one_way_light_time_bounds(self) -> None:
        """OWLT across Mars-Jupiter corridor must be strictly clamped within 12 - 40 min."""
        net = DeepSpaceNetwork(min_owlt_min=12.0, max_owlt_min=40.0)
        node_mars = AMUNode("AMU-01", "Mars", 1.52)
        node_europa = AMUNode("SENTRY-01", "Europa", 5.20)

        # Test various angular configurations
        for angle_deg in [0.0, 30.0, 60.0, 90.0, 135.0, 180.0]:
            rad = angle_deg * 3.1415926535 / 180.0
            owlt_sec = net.calculate_owlt(node_mars, node_europa, angular_delta_rad=rad)
            owlt_min = owlt_sec / 60.0
            self.assertGreaterEqual(
                owlt_min, 12.0, f"OWLT below 12.0 min: {owlt_min:.2f} min at angle {angle_deg}"
            )
            self.assertLessEqual(
                owlt_min, 40.0, f"OWLT above 40.0 min: {owlt_min:.2f} min at angle {angle_deg}"
            )

    def test_event_taxonomy_classes(self) -> None:
        """Verify all three priority event classes behave correctly."""
        node = AMUNode("AMU-01", "Mars", 1.52)
        ev_sentry = node.record_local_event(
            EventType.SENTRY_ALERT,
            10.0,
            {"hazard": "DEBRIS", "urgency": "CRITICAL"},
        )
        ev_tx = node.record_local_event(
            EventType.TRANSACTION,
            20.0,
            {"resource": "REGOLITH", "tons": 25.0},
        )
        ev_rep = node.record_local_event(
            EventType.REPLICATION,
            30.0,
            {"state_hash": "0xABC123"},
        )

        self.assertEqual(ev_sentry.event_type, EventType.SENTRY_ALERT)
        self.assertEqual(ev_tx.event_type, EventType.TRANSACTION)
        self.assertEqual(ev_rep.event_type, EventType.REPLICATION)
        self.assertEqual(ev_sentry.logical_time, 1)
        self.assertEqual(ev_tx.logical_time, 2)
        self.assertEqual(ev_rep.logical_time, 3)

    def test_simulator_node_count_validation(self) -> None:
        """Simulator must accept between 3 and 5 nodes, rejecting invalid counts."""
        sim3 = LamportSwarmSimulator(num_nodes=3)
        self.assertEqual(len(sim3.nodes), 3)

        sim5 = LamportSwarmSimulator(num_nodes=5)
        self.assertEqual(len(sim5.nodes), 5)

        with self.assertRaises(ValueError):
            LamportSwarmSimulator(num_nodes=2)

        with self.assertRaises(ValueError):
            LamportSwarmSimulator(num_nodes=6)

    def test_full_scenario_execution_and_statistics(self) -> None:
        """Execute full scenario across 3, 4, and 5 nodes and verify invariant checks."""
        for n in [3, 4, 5]:
            sim = LamportSwarmSimulator(num_nodes=n, seed=n * 10)
            sim.run_scenario(duration_hours=6.0)
            stats = sim.get_summary_statistics()

            self.assertTrue(stats["monotonicity_verified"])
            self.assertTrue(stats["total_order_verified"])
            self.assertTrue(stats["convergence_verified"])
            self.assertGreater(stats["packets_delivered"], 0)
            self.assertGreater(stats["packets_dropped"], 0)
            self.assertGreaterEqual(stats["min_owlt_min"], 12.0)
            self.assertLessEqual(stats["max_owlt_min"], 40.0)


if __name__ == "__main__":
    unittest.main()

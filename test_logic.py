"""Behaviour checks:  python3 test_logic.py"""
import random
from logic import TAGS, ROUTINES
from plcsim import PLC


def start():
    p = PLC(TAGS, ROUTINES)
    p.v.update(Stop_PB=1, EStop_OK=1, Pusher_Home=1)
    p.scan()
    p.v["Start_PB"] = 1; p.run_for(100); p.v["Start_PB"] = 0
    assert p.v["Conveyor"]
    return p


def run(p, ms, pusher=True):
    """Scan, with a pusher that follows the solenoid."""
    for _ in range(ms // p.scan_ms):
        p.scan()
        if pusher:
            p.v["Pusher_Out"] = p.v["Reject_Sol"]
            p.v["Pusher_Home"] = int(not p.v["Reject_Sol"])


def inspect(p, good):
    p.v.update(PE_Inspect=1, Height_OK=int(good), Surface_OK=1)
    run(p, 300)
    p.v["PE_Inspect"] = 0
    run(p, 100)


def arrive(p):
    p.v["PE_Reject"] = 1
    pushed = False
    for _ in range(30):
        run(p, 10)
        pushed |= bool(p.v["Reject_Sol"])
    p.v["PE_Reject"] = 0
    run(p, 100)
    return pushed


def counts(p):
    return tuple(p.v[n] for n in ("Total_Cnt.ACC", "Good_Cnt.ACC", "Reject_Cnt.ACC", "Track_Ctrl.POS"))


def test_results_follow_the_parts_in_order():
    p = start()
    parts = [True, False, False, True, False]
    for g in parts:
        inspect(p, g)
    assert counts(p) == (5, 0, 0, 5)
    assert [arrive(p) for _ in parts] == [not g for g in parts]
    assert counts(p) == (5, 2, 3, 0) and not p.v["Fault"]


def test_counts_balance_with_random_traffic():
    random.seed(2)
    p = start()
    queue = []
    for _ in range(500):
        if len(queue) < 19 and (not queue or random.random() < 0.5):
            queue.append(random.random() < 0.7); inspect(p, queue[-1])
        else:
            assert arrive(p) == (not queue.pop(0))
        total, good, rej, transit = counts(p)
        assert total == good + rej + transit and not p.v["Fault"]


def test_stop_and_restart_does_not_double_count():
    p = start()
    p.v.update(PE_Inspect=1, Height_OK=1, Surface_OK=1); run(p, 300)
    p.v["Stop_PB"] = 0; run(p, 200)
    assert not p.v["Conveyor"]
    p.v["Stop_PB"] = 1; p.v["Start_PB"] = 1; run(p, 200)
    assert p.v["Conveyor"] and counts(p) == (1, 0, 0, 1)


def test_estop_latches_and_needs_reset():
    p = start()
    p.v["EStop_OK"] = 0; run(p, 50)
    assert not p.v["Conveyor"] and p.v["Fault_Code"] == 1 and p.v["Light_Red"]
    p.v["EStop_OK"] = 1; p.v["Start_PB"] = 1; run(p, 200)
    assert not p.v["Conveyor"], "must not restart before reset"
    p.v["Reset_PB"] = 1; run(p, 200)
    assert p.v["Conveyor"] and not p.v["Fault"]


def expect_fault(p, code):
    assert p.v["Fault_Code"] == code and not p.v["Conveyor"], p.v["Fault_Code"]


def test_untracked_part():
    p = start(); arrive(p); expect_fault(p, 2)


def test_tracking_full():
    p = start()
    for _ in range(21):
        inspect(p, True)
    expect_fault(p, 3)
    assert counts(p)[0] == 20


def test_lost_part_then_clear():
    p = start(); inspect(p, True); run(p, 11000); expect_fault(p, 4)
    p.v["Clear_PB"] = 1; run(p, 100); p.v["Clear_PB"] = 0
    p.v["Reset_PB"] = 1; run(p, 100); p.v["Reset_PB"] = 0
    total, good, rej, transit = counts(p)
    assert total == good + rej + transit + p.v["Removed_Count"]
    p.v["Start_PB"] = 1; run(p, 200)
    assert p.v["Conveyor"] and not p.v["Fault"]


def test_blocked_sensor():
    p = start(); p.v["PE_Inspect"] = 1; run(p, 6000); expect_fault(p, 5)


def test_stuck_pusher():
    p = start(); inspect(p, False)
    p.v["PE_Reject"] = 1; run(p, 100, pusher=False); p.v["PE_Reject"] = 0
    run(p, 1500, pusher=False)
    expect_fault(p, 6)
    assert not p.v["Reject_Sol"]


if __name__ == "__main__":
    tests = [f for n, f in dict(globals()).items() if n.startswith("test_")]
    for f in tests:
        f(); print("pass", f.__name__)
    print(f"{len(tests)} passed")

# -*- coding: utf-8 -*-
"""conftest collects the garbage of closed Tk windows on the main thread right after the test that made them
(a tkinter __del__ in a worker thread deadlocked / stalled threaded tests - see conftest.py)."""
import gc
import threading

import pytest

import conftest

tk = pytest.importorskip("tkinter")


def _root():
    try:
        return tk.Tk()
    except tk.TclError as e:                           # the hosted Windows runner sometimes cannot start Tk
        pytest.skip("Tk is not usable here: {}".format(str(e)[:80]))


def test_creating_a_tk_root_is_counted():
    before = conftest._TK_CREATED["n"]
    root = _root()
    root.withdraw()
    root.destroy()
    assert conftest._TK_CREATED["n"] == before + 1


def test_the_counter_was_reset_and_the_garbage_collected_after_the_previous_test():
    # the autouse fixture ran after test_creating_a_tk_root_is_counted
    assert conftest._TK_CREATED["n"] == 0


def test_a_tk_variable_left_in_a_cycle_is_finalised_on_the_main_thread_not_on_a_worker():
    """The scenario of the bug: a closed window leaves a StringVar in a cycle; collecting it in the main thread
    (what the fixture does) means no worker thread can trigger its __del__ later."""
    root = _root()
    var = tk.StringVar(root, "x")
    holder = {"var": var}
    holder["self"] = holder                            # a reference cycle: only the cyclic GC can free it
    root.destroy()
    del var, holder
    finalised_in = []
    original = tk.Variable.__del__

    def spy(self):
        finalised_in.append(threading.current_thread())
        try:
            original(self)
        except Exception:                              # noqa: BLE001 - the root is already destroyed
            pass
    tk.Variable.__del__ = spy
    try:
        gc.collect()                                   # main thread
    finally:
        tk.Variable.__del__ = original
    assert finalised_in and all(t is threading.main_thread() for t in finalised_in)


def test_the_wrapper_is_installed_once():
    first = tk.Tk.__init__
    conftest._count_tk_roots()
    assert tk.Tk.__init__ is first and getattr(first, "_gb_counting", False)

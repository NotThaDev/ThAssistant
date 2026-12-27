// Runs the countdown rules of ThaTimer on a computer. No framework.
// Build and run: g++ -std=c++17 -Wall -Wextra -Werror firmware/tests/test_timer.cc -o /tmp/test_timer && /tmp/test_timer

#include <cstdint>
#include <cstdio>

#include "../boards/tha-freenove-2.8/tha_timer.h"

// assert() is disabled by NDEBUG, so the checks are explicit and always run.
#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            std::printf("%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); \
            return 1;                                                        \
        }                                                                    \
    } while (0)

using State = ThaTimer::State;

int main() {
    // Set and remaining (rounded up).
    {
        ThaTimer t;
        CHECK(t.Set(10, 1000));
        CHECK(t.state() == State::kRunning);
        CHECK(t.total() == 10);
        CHECK(t.Remaining(1000) == 10);
        CHECK(t.Remaining(1001) == 10);   // 9.999 s left -> 10
        CHECK(t.Remaining(2000) == 9);    // 9 s left
        CHECK(t.Remaining(10999) == 1);   // 1 ms left -> 1
        CHECK(t.Remaining(11000) == 0);   // time is over
    }

    // Second set refused while running; first one unchanged.
    {
        ThaTimer t;
        CHECK(t.Set(5, 0));
        CHECK(!t.Set(99, 0));
        CHECK(t.total() == 5);
        CHECK(t.Remaining(0) == 5);
    }

    // Cancel, and cancel with nothing.
    {
        ThaTimer t;
        CHECK(!t.Cancel());
        CHECK(t.Set(5, 0));
        CHECK(t.Cancel());
        CHECK(t.state() == State::kOff);
        CHECK(t.Remaining(0) == 0);
    }

    // End while idle -> ringing.
    {
        ThaTimer t;
        CHECK(t.Set(1, 0));
        t.Update(1000, true);
        CHECK(t.state() == State::kRinging);
    }

    // End while busy -> due, stays due, then ringing when idle.
    {
        ThaTimer t;
        CHECK(t.Set(1, 0));
        t.Update(1000, false);
        CHECK(t.state() == State::kDue);
        t.Update(2000, false);
        CHECK(t.state() == State::kDue);
        t.Update(3000, true);
        CHECK(t.state() == State::kRinging);
    }

    // Set refused and cancel accepted while due.
    {
        ThaTimer t;
        CHECK(t.Set(1, 0));
        t.Update(1000, false);
        CHECK(t.state() == State::kDue);
        CHECK(!t.Set(5, 1000));
        CHECK(t.Cancel());
        CHECK(t.state() == State::kOff);
    }

    // StopRinging: true while ringing, false otherwise.
    {
        ThaTimer t;
        CHECK(!t.StopRinging());
        CHECK(t.Set(5, 0));
        CHECK(!t.StopRinging());
        t.Update(5000, true);
        CHECK(t.state() == State::kRinging);
        CHECK(t.StopRinging());
        CHECK(t.state() == State::kOff);
    }

    // Leaving idle while ringing -> off.
    {
        ThaTimer t;
        CHECK(t.Set(1, 0));
        t.Update(1000, true);
        CHECK(t.state() == State::kRinging);
        t.Update(1500, false);
        CHECK(t.state() == State::kOff);
    }

    // Exactly one minute -> missed, counted from the start of the ring, not from the end of the timer.
    {
        ThaTimer t;
        CHECK(t.Set(10, 0));          // time is over at 10000 ms
        t.Update(10000, false);       // due
        t.Update(20000, true);        // rings at 20000 ms
        CHECK(t.state() == State::kRinging);
        t.Update(79999, true);        // 59.999 s after the ring
        CHECK(t.state() == State::kRinging);
        t.Update(80000, true);        // exactly one minute after the ring
        CHECK(t.state() == State::kMissed);
    }

    // Missed -> off when leaving idle.
    {
        ThaTimer t;
        CHECK(t.Set(1, 0));
        t.Update(1000, true);
        t.Update(61000, true);
        CHECK(t.state() == State::kMissed);
        t.Update(61500, false);
        CHECK(t.state() == State::kOff);
    }

    // A new timer after missed and after off.
    {
        ThaTimer t;
        CHECK(t.Set(1, 0));
        t.Update(1000, true);
        t.Update(61000, true);
        CHECK(t.state() == State::kMissed);
        CHECK(t.Set(5, 70000));
        CHECK(t.state() == State::kRunning);
        CHECK(t.Cancel());
        CHECK(t.Set(7, 80000));
        CHECK(t.state() == State::kRunning);
        CHECK(t.total() == 7);
    }

    // 86400 seconds works.
    {
        ThaTimer t;
        CHECK(t.Set(86400, 0));
        CHECK(t.Remaining(0) == 86400);
        CHECK(t.Remaining(86399999) == 1);
        t.Update(86400000, true);
        CHECK(t.state() == State::kRinging);
    }

    std::printf("timer: ok\n");
    return 0;
}

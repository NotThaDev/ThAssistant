#ifndef THA_TIMER_H
#define THA_TIMER_H

#include <cstdint>

// The rules of the countdown, without LVGL or ESP-IDF, so firmware/tests/test_timer.cc runs them on a computer.
// Not thread safe: ThaDisplay owns it and holds the display lock.
class ThaTimer {
public:
    enum class State {
        kOff,
        kRunning,
        kDue,      // the time is over, but the board is busy and cannot ring yet
        kRinging,
        kMissed,   // it rang for a minute and nobody stopped it
    };
    static constexpr int64_t kRingMs = 60000;

    // False if a timer is already running or about to ring.
    bool Set(int seconds, int64_t now_ms) {
        if (state_ == State::kRunning || state_ == State::kDue) return false;
        total_ = seconds;
        end_ms_ = now_ms + static_cast<int64_t>(seconds) * 1000;
        state_ = State::kRunning;
        return true;
    }

    // False if there is nothing to cancel.
    bool Cancel() {
        if (state_ == State::kOff || state_ == State::kMissed) return false;
        state_ = State::kOff;
        return true;
    }

    // BOOT and touch: true if it was ringing.
    bool StopRinging() {
        if (state_ != State::kRinging) return false;
        state_ = State::kOff;
        return true;
    }

    // Called at every frame. `idle`: no conversation, pairing or update is going on.
    void Update(int64_t now_ms, bool idle) {
        if (state_ == State::kRunning && now_ms >= end_ms_) state_ = State::kDue;
        if (state_ == State::kDue && idle) {
            state_ = State::kRinging;
            ring_ms_ = now_ms;
        }
        if ((state_ == State::kRinging || state_ == State::kMissed) && !idle) state_ = State::kOff;
        if (state_ == State::kRinging && now_ms - ring_ms_ >= kRingMs) state_ = State::kMissed;
    }

    State state() const { return state_; }
    int total() const { return total_; }
    // Whole seconds left, rounded up: 0 only when the time is over.
    int Remaining(int64_t now_ms) const {
        if (state_ != State::kRunning || now_ms >= end_ms_) return 0;
        return static_cast<int>((end_ms_ - now_ms + 999) / 1000);
    }

private:
    State state_ = State::kOff;
    int total_ = 0;
    int64_t end_ms_ = 0;
    int64_t ring_ms_ = 0;
};

#endif  // THA_TIMER_H

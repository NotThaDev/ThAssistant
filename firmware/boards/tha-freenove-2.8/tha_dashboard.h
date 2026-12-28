#ifndef THA_DASHBOARD_H
#define THA_DASHBOARD_H

#include <lvgl.h>

#include "tha_motion.h"

#include <string>

// What the server sends with show_dashboard("meteo"). The words are already in Tha's language.
struct ThaWeather {
    std::string city, day, text, icon;
    bool has_temp = false, has_rain = false;
    int temp = 0, max = 0, min = 0, rain = 0;
};

// The weather, clock and timer views of docs/assets/dashboard-mockup.html, around the small Tha.
// Every call needs the display lock.
class ThaDashboard {
public:
    enum class View { kNone, kWeather, kClock, kTimer };

    void Create(lv_obj_t* screen, const lv_font_t* text_font);  // everything starts hidden
    void SetTextFont(const lv_font_t* text_font);
    void SetWeather(const ThaWeather& weather);
    void Show(View view, View leaving = View::kNone);  // leaving: still on the screen during a transition
    // Puts the pieces of both views where they are u ms after the change started; past its end, all in place.
    void Move(View from, View to, ThaMotion::Style style, float u);
    void UpdateClock();  // cheap to call at every frame
    // bell: the time is over. digits: false while 00:00 blinks. shake: sideways offset of the bell in px.
    void UpdateTimer(int remaining, int total, bool bell, bool digits, int shake);

    static std::string FormatTime(int seconds);  // MM:SS or H:MM:SS

private:
    static constexpr int kCells = 8;     // "HH:MM:SS"
    static constexpr int kIconLines = 9;

    struct Line {
        lv_obj_t* obj = nullptr;
        lv_point_precise_t pts[5];  // lv_line keeps this pointer, so it lives here (integers)
    };

    lv_obj_t* Label(lv_obj_t* parent, const lv_font_t* font, uint32_t color);
    lv_obj_t* Rect(lv_obj_t* parent, float cx, float cy, float w, float h, float r, uint32_t color);
    void SetLine(Line& line, lv_obj_t* parent, const float (*pts)[2], int n, uint32_t color, float width);
    void DrawIcon(const std::string& name);
    template <typename F>
    void ForEachPiece(View view, F place);

    View view_ = View::kNone, leaving_ = View::kNone;
    lv_obj_t* weather_ = nullptr;
    lv_obj_t* clock_ = nullptr;
    lv_obj_t* timer_ = nullptr;

    lv_obj_t* city_ = nullptr;
    lv_obj_t* day_ = nullptr;
    lv_obj_t* icon_ = nullptr;  // 80x72 box, redrawn by DrawIcon
    lv_obj_t* temp_ = nullptr;
    lv_obj_t* text_ = nullptr;
    lv_obj_t* max_box_ = nullptr;  // mark and label
    lv_obj_t* max_ = nullptr;
    lv_obj_t* min_box_ = nullptr;
    lv_obj_t* min_ = nullptr;
    lv_obj_t* rain_box_ = nullptr;  // drop and label, hidden when there is no chance of rain
    lv_obj_t* rain_ = nullptr;
    Line icon_lines_[kIconLines];
    Line max_mark_, min_mark_, drop_mark_, bell_line_;

    lv_obj_t* clock_time_ = nullptr;
    lv_obj_t* clock_date_ = nullptr;
    std::string shown_clock_;

    lv_obj_t* cells_[kCells] = {};  // one label per character: Montserrat digits differ in width
    std::string shown_time_;
    lv_obj_t* track_ = nullptr;
    lv_obj_t* bar_ = nullptr;
    lv_obj_t* bell_ = nullptr;
};

#endif  // THA_DASHBOARD_H

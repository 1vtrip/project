// C++ Data Engine для расписания БГУИР.
// Вызов: schedule_engine <номер_группы> <YYYY-MM-DD>
// Stdout: одна строка из семи полей через табуляцию на занятие.
// Коды выхода: 0 — успех, 2 — группа не найдена, 1 — ошибка.

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <winhttp.h>
#else
#include <curl/curl.h>
#endif

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <chrono>
#include <ctime>
#include <iostream>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

using json = nlohmann::json;

namespace {

constexpr std::array<const char*, 7> kRussianDays = {
    u8"Понедельник", u8"Вторник", u8"Среда", u8"Четверг",
    u8"Пятница", u8"Суббота", u8"Воскресенье"
};

struct HttpResponse {
    long status;
    std::string body;
};

#ifdef _WIN32

using InternetHandle = std::unique_ptr<void, decltype(&WinHttpCloseHandle)>;

std::runtime_error WinHttpError(const char* operation) {
    const DWORD code = GetLastError();
    return std::runtime_error(std::string(operation) + " failed (WinHTTP " +
                              std::to_string(code) + ")");
}

HttpResponse HttpGet(const std::string& path, int timeoutMs) {
    const InternetHandle session(
        WinHttpOpen(L"schedule_engine/1.0", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
                    WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0),
        WinHttpCloseHandle);
    if (!session) throw WinHttpError("WinHttpOpen");
    if (!WinHttpSetTimeouts(session.get(), timeoutMs, timeoutMs, timeoutMs, timeoutMs)) {
        throw WinHttpError("WinHttpSetTimeouts");
    }

    const InternetHandle connection(
        WinHttpConnect(session.get(), L"iis.bsuir.by", INTERNET_DEFAULT_HTTPS_PORT, 0),
        WinHttpCloseHandle);
    if (!connection) throw WinHttpError("WinHttpConnect");

    const std::wstring widePath(path.begin(), path.end());
    const InternetHandle request(
        WinHttpOpenRequest(connection.get(), L"GET", widePath.c_str(), nullptr,
                           WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES,
                           WINHTTP_FLAG_SECURE),
        WinHttpCloseHandle);
    if (!request) throw WinHttpError("WinHttpOpenRequest");

    constexpr wchar_t acceptHeader[] = L"Accept: application/json, text/plain;q=0.9\r\n";
    constexpr DWORD acceptLength = sizeof(acceptHeader) / sizeof(wchar_t) - 1;
    if (!WinHttpSendRequest(request.get(), acceptHeader, acceptLength,
                            WINHTTP_NO_REQUEST_DATA, 0, 0, 0)) {
        throw WinHttpError("WinHttpSendRequest");
    }
    if (!WinHttpReceiveResponse(request.get(), nullptr)) {
        throw WinHttpError("WinHttpReceiveResponse");
    }

    DWORD status = 0;
    DWORD statusSize = sizeof(status);
    if (!WinHttpQueryHeaders(request.get(), WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                             WINHTTP_HEADER_NAME_BY_INDEX, &status, &statusSize,
                             WINHTTP_NO_HEADER_INDEX)) {
        throw WinHttpError("WinHttpQueryHeaders");
    }

    HttpResponse response{static_cast<long>(status), {}};
    char buffer[8192];
    for (;;) {
        DWORD received = 0;
        if (!WinHttpReadData(request.get(), buffer, sizeof(buffer), &received)) {
            throw WinHttpError("WinHttpReadData");
        }
        if (received == 0) return response;
        response.body.append(buffer, received);
    }
}

#else

struct CurlRuntime {
    CurlRuntime() {
        if (curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK) {
            throw std::runtime_error("curl_global_init failed");
        }
    }

    ~CurlRuntime() { curl_global_cleanup(); }
};

std::size_t WriteBody(char* data, std::size_t size, std::size_t count,
                      void* target) noexcept {
    const std::size_t length = size * count;
    try {
        static_cast<std::string*>(target)->append(data, length);
        return length;
    } catch (...) {
        return 0;
    }
}

HttpResponse HttpGet(const std::string& path, int timeoutMs) {
    static const CurlRuntime runtime;
    const std::unique_ptr<curl_slist, decltype(&curl_slist_free_all)> headers(
        curl_slist_append(nullptr, "Accept: application/json, text/plain;q=0.9"),
        curl_slist_free_all);
    if (!headers) throw std::runtime_error("curl_slist_append failed");
    const std::unique_ptr<CURL, decltype(&curl_easy_cleanup)> request(
        curl_easy_init(), curl_easy_cleanup);
    if (!request) throw std::runtime_error("curl_easy_init failed");

    const auto setOption = [&](CURLoption option, auto value) {
        const CURLcode result = curl_easy_setopt(request.get(), option, value);
        if (result != CURLE_OK) throw std::runtime_error(curl_easy_strerror(result));
    };

    const std::string url = "https://iis.bsuir.by" + path;
    HttpResponse response{};
    setOption(CURLOPT_URL, url.c_str());
    setOption(CURLOPT_HTTPHEADER, headers.get());
    setOption(CURLOPT_USERAGENT, "schedule_engine/1.0");
    setOption(CURLOPT_NOSIGNAL, 1L);
    setOption(CURLOPT_CONNECTTIMEOUT_MS, static_cast<long>(timeoutMs));
    setOption(CURLOPT_TIMEOUT_MS, static_cast<long>(timeoutMs));
    const curl_write_callback writer = WriteBody;
    setOption(CURLOPT_WRITEFUNCTION, writer);
    setOption(CURLOPT_WRITEDATA, static_cast<void*>(&response.body));

    const CURLcode result = curl_easy_perform(request.get());
    if (result != CURLE_OK) throw std::runtime_error(curl_easy_strerror(result));
    if (curl_easy_getinfo(request.get(), CURLINFO_RESPONSE_CODE, &response.status) != CURLE_OK) {
        throw std::runtime_error("curl_easy_getinfo failed");
    }
    return response;
}

#endif

struct Date {
    int year;
    int month;
    int day;
};

bool IsDigit(char c) {
    return c >= '0' && c <= '9';
}

int ParseDigits(std::string_view text) {
    int number = 0;
    for (const char digit : text) {
        if (!IsDigit(digit)) return -1;
        number = number * 10 + digit - '0';
    }
    return number;
}

bool IsLeapYear(int year) {
    return year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
}

std::optional<Date> MakeDate(std::string_view year, std::string_view month,
                             std::string_view day) {
    constexpr std::array<int, 12> daysInMonth = {31, 28, 31, 30, 31, 30,
                                                  31, 31, 30, 31, 30, 31};
    const Date date{ParseDigits(year), ParseDigits(month), ParseDigits(day)};
    if (date.year < 1 || date.month < 1 || date.month > 12 || date.day < 1) {
        return std::nullopt;
    }
    const int leapDay = date.month == 2 && IsLeapYear(date.year);
    if (date.day > daysInMonth[date.month - 1] + leapDay) return std::nullopt;
    return date;
}

std::optional<Date> ParseIsoDate(std::string_view text) {
    if (text.size() != 10 || text[4] != '-' || text[7] != '-') return std::nullopt;
    return MakeDate(text.substr(0, 4), text.substr(5, 2), text.substr(8, 2));
}

Date TodayInMinsk() {
    const auto minsk = std::chrono::system_clock::now() + std::chrono::hours(3);
    const auto time = std::chrono::system_clock::to_time_t(minsk);
    const std::tm* calendar = std::gmtime(&time);
    if (!calendar) throw std::runtime_error("could not determine today's date");
    return {calendar->tm_year + 1900, calendar->tm_mon + 1, calendar->tm_mday};
}

// Нумерация календарных дней исключает смещение дат из-за часового пояса ОС.
int DayNumber(Date date) {
    constexpr std::array<int, 12> daysBeforeMonth = {0, 31, 59, 90, 120, 151,
                                                    181, 212, 243, 273, 304, 334};
    const int year = date.year;
    const int leapDays = (year + 3) / 4 - (year + 99) / 100 + (year + 399) / 400;
    const int leapDay = date.month > 2 && IsLeapYear(year);
    return 365 * year + leapDays + daysBeforeMonth[date.month - 1] + leapDay + date.day - 1;
}

int Weekday(int dayNumber) {
    // День 0 — суббота, а kRussianDays начинается с понедельника.
    return (dayNumber + 5) % 7;
}

int Monday(int dayNumber) {
    return dayNumber - Weekday(dayNumber);
}

int AcademicYear(Date date) {
    return date.year - (date.month < 9);
}

int StudyWeek(Date date, Date today, int currentWeek) {
    const bool useApiWeek = currentWeek >= 1 && currentWeek <= 4 &&
                            AcademicYear(date) == AcademicYear(today);
    const int referenceDay = useApiWeek ? DayNumber(today)
                                       : DayNumber({AcademicYear(date), 9, 1});
    const int referenceWeek = useApiWeek ? currentWeek : 1;
    const int weeksBetween = (Monday(DayNumber(date)) - Monday(referenceDay)) / 7;
    return ((referenceWeek - 1 + weeksBetween) % 4 + 4) % 4 + 1;
}

const json* Field(const json& object, const char* key) {
    const auto it = object.find(key);
    return it == object.end() || it->is_null() ? nullptr : &*it;
}

std::string TextField(const json& object, const char* key) {
    const json* value = Field(object, key);
    if (!value) return {};
    if (!value->is_string()) {
        throw std::runtime_error(std::string("invalid API field: ") + key);
    }
    return value->get<std::string>();
}

const json* Collection(const json& object, const char* key, bool array) {
    const json* value = Field(object, key);
    if (value && !(array ? value->is_array() : value->is_object())) {
        throw std::runtime_error(std::string("invalid API field: ") + key);
    }
    return value;
}

int FetchCurrentWeek() {
    try {
        const HttpResponse response = HttpGet("/api/v1/schedule/current-week", 10000);
        if (response.status != 200) return 0;

        const json parsed = json::parse(response.body, nullptr, false);
        const json* value = parsed.is_object() ? Field(parsed, "week") : &parsed;
        if (value && value->is_number_integer() && *value >= 1 && *value <= 4) {
            return value->get<int>();
        }
    } catch (const std::runtime_error&) {
        // При недоступности эндпоинта используется календарный расчёт.
    }
    return 0;
}

std::optional<int> DateField(const json& object, const char* key) {
    const std::string text = TextField(object, key);
    if (text.empty()) return std::nullopt;

    const std::string_view view = text;
    auto date = ParseIsoDate(view);
    if (!date && view.size() == 10 && view[2] == '.' && view[5] == '.') {
        date = MakeDate(view.substr(6, 4), view.substr(3, 2), view.substr(0, 2));
    }
    if (!date) throw std::runtime_error(std::string("invalid API date: ") + key);
    return DayNumber(*date);
}

bool InRange(int day, std::optional<int> start, std::optional<int> end) {
    return (!start || day >= *start) && (!end || day <= *end);
}

bool MatchesWeek(const json& lesson, int week) {
    const json* weeks = Collection(lesson, "weekNumber", true);
    return !weeks || weeks->empty() ||
           std::any_of(weeks->begin(), weeks->end(), [week](const json& value) {
               return value.is_number_integer() && value == week;
           });
}

std::string Initial(const std::string& name) {
    if (name.empty()) return {};
    std::size_t length = 1;
    while (length < name.size() &&
           (static_cast<unsigned char>(name[length]) & 0xC0) == 0x80) {
        ++length;
    }
    return name.substr(0, length) + ".";
}

std::string TeacherName(const json& employee) {
    std::string result = TextField(employee, "lastName");
    std::string initials = Initial(TextField(employee, "firstName")) +
                           Initial(TextField(employee, "middleName"));
    if (!result.empty() && !initials.empty()) result += ' ';
    return result + initials;
}

std::string JoinList(const json& lesson, const char* key, bool teachers) {
    const json* items = Field(lesson, key);
    if (!items || !items->is_array()) return {};

    std::string result;
    for (const auto& item : *items) {
        if (!teachers && !item.is_string()) continue;
        const std::string text = teachers ? TeacherName(item) : item.get<std::string>();
        if (text.empty()) continue;
        if (!result.empty()) result += ',';
        result += text;
    }
    return result;
}

using Row = std::array<std::string, 7>;

Row MakeRow(const json& lesson) {
    auto subject = TextField(lesson, "subjectFullName");
    if (subject.empty()) subject = TextField(lesson, "subject");
    int subgroup = 0;
    if (const json* value = Field(lesson, "numSubgroup")) {
        if (!value->is_number_integer() || (*value != 0 && *value != 1 && *value != 2)) {
            throw std::runtime_error("invalid API subgroup (expected 0, 1 or 2)");
        }
        subgroup = value->get<int>();
    }

    Row fields = {TextField(lesson, "startLessonTime"), TextField(lesson, "endLessonTime"),
                  subject, TextField(lesson, "lessonTypeAbbrev"),
                  JoinList(lesson, "auditories", false), std::to_string(subgroup),
                  JoinList(lesson, "employees", true)};

    for (auto& field : fields) {
        for (char& c : field) {
            if (static_cast<unsigned char>(c) < ' ') c = ' ';
        }
    }
    return fields;
}

void CollectWeeklyRows(std::vector<Row>& rows, const json* schedules, int day, int week,
                       bool allowRecurring, bool requireStartDate) {
    if (!schedules) return;

    for (std::size_t weekday = 0; weekday < kRussianDays.size(); ++weekday) {
        const json* lessons = Collection(*schedules, kRussianDays[weekday], true);
        if (!lessons) continue;

        for (const auto& lesson : *lessons) {
            if (!lesson.is_object()) throw std::runtime_error("invalid lesson in API response");
            const auto exactDay = DateField(lesson, "dateLesson");
            if (exactDay) {
                if (*exactDay == day) rows.push_back(MakeRow(lesson));
                continue;
            }

            if (!allowRecurring || weekday != static_cast<std::size_t>(Weekday(day))) continue;
            const auto start = DateField(lesson, "startLessonDate");
            const auto end = DateField(lesson, "endLessonDate");
            if (requireStartDate && !start) continue;
            if (InRange(day, start, end) && MatchesWeek(lesson, week)) {
                rows.push_back(MakeRow(lesson));
            }
        }
    }
}

std::vector<Row> SelectRows(const json& root, Date date, int week) {
    if (!root.is_object()) throw std::runtime_error("invalid schedule response");
    const bool legacy = std::any_of(kRussianDays.begin(), kRussianDays.end(),
                                    [&](const char* day) { return root.contains(day); });
    if (!legacy && !root.contains("schedules") && !root.contains("nextSchedules") &&
        !root.contains("exams")) {
        throw std::runtime_error("schedule fields are missing in API response");
    }

    const int day = DayNumber(date);
    const auto termStart = DateField(root, "startDate");
    const auto termEnd = DateField(root, "endDate");
    const json* schedules = legacy && !root.contains("schedules")
        ? &root
        : Collection(root, "schedules", false);
    const bool hasCurrentLessons = schedules &&
        std::any_of(schedules->begin(), schedules->end(), [](const json& lessons) {
            return lessons.is_array() && !lessons.empty();
        });

    std::vector<Row> rows;
    CollectWeeklyRows(rows, schedules, day, week, InRange(day, termStart, termEnd), false);
    CollectWeeklyRows(rows, Collection(root, "nextSchedules", false), day, week,
                      termEnd ? day > *termEnd : !hasCurrentLessons, true);

    if (const json* exams = Collection(root, "exams", true)) {
        for (const auto& exam : *exams) {
            if (!exam.is_object()) throw std::runtime_error("invalid exam in API response");
            const auto exactDay = DateField(exam, "dateLesson");
            if (exactDay && *exactDay == day) rows.push_back(MakeRow(exam));
        }
    }

    std::stable_sort(rows.begin(), rows.end(), [](const Row& a, const Row& b) {
        return a.front() < b.front();
    });
    return rows;
}

void PrintRows(const std::vector<Row>& rows) {
    if (rows.empty()) return;

#ifdef _WIN32
    DWORD consoleMode = 0;
    const UINT previousCodePage =
        GetConsoleMode(GetStdHandle(STD_OUTPUT_HANDLE), &consoleMode) ? GetConsoleOutputCP() : 0;
    const bool restoreCodePage =
        previousCodePage != 0 && previousCodePage != CP_UTF8 && SetConsoleOutputCP(CP_UTF8);
#endif

    for (const auto& row : rows) {
        std::cout << row.front();
        for (std::size_t i = 1; i < row.size(); ++i) std::cout << '\t' << row[i];
        std::cout << '\n';
    }

#ifdef _WIN32
    if (restoreCodePage) {
        std::cout.flush();
        SetConsoleOutputCP(previousCodePage);
    }
#endif
}

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc != 3) {
            throw std::runtime_error("usage: schedule_engine <group> <YYYY-MM-DD>");
        }
        const std::string group = argv[1];
        if (group.size() != 6 || !std::all_of(group.begin(), group.end(), IsDigit)) {
            throw std::runtime_error("group number must contain six digits");
        }

        const auto requestedDate = ParseIsoDate(argv[2]);
        if (!requestedDate) {
            throw std::runtime_error("invalid date (expected YYYY-MM-DD)");
        }

        const Date today = TodayInMinsk();
        const Date date = *requestedDate;

        const HttpResponse response = HttpGet("/api/v1/schedule?studentGroup=" + group, 20000);
        if (response.status == 404) return 2;
        if (response.status != 200) {
            throw std::runtime_error("IIS returned HTTP " + std::to_string(response.status) +
                                     " for group " + group);
        }
        const json schedule = json::parse(response.body);
        const int week = AcademicYear(date) == AcademicYear(today) ? FetchCurrentWeek() : 0;
        PrintRows(SelectRows(schedule, date, StudyWeek(date, today, week)));
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}

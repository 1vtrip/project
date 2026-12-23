// C++-хранилище подписок бота: таблица «беседа → номер группы» в SQLite.
// Вызов: chat_store <файл_базы> <команда> [аргументы]
//   init                     создать файл базы и таблицу, если их нет
//   set <chat_id> <группа>   привязать беседу к группе или сменить группу
//   get <chat_id>            вывести номер группы беседы
//   remove <chat_id>         удалить подписку (повторное удаление не ошибка)
//   list                     все подписки, по строке «группа<TAB>chat_id»
// Коды выхода: 0 — успех, 3 — беседа не найдена (только get), 1 — ошибка.

#include <sqlite3.h>

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <vector>

namespace {

constexpr int kNotFound = 3;
constexpr int kBusyTimeoutMs = 5000;
constexpr const char* kUsage =
    "usage: chat_store <db> init | set <chat_id> <group> | get <chat_id> | "
    "remove <chat_id> | list";

using Connection = std::unique_ptr<sqlite3, decltype(&sqlite3_close)>;

struct Subscription {
    std::string group;
    std::int64_t chatId;
};

// Ошибка SQLite вместе с текстом, который вернула сама библиотека.
std::runtime_error SqliteError(sqlite3* db, const char* operation) {
    return std::runtime_error(std::string(operation) + " failed: " + sqlite3_errmsg(db));
}

// Подготовленный запрос. Значения подставляет SQLite через bind, а не склейка строк,
// поэтому SQL-инъекция невозможна. sqlite3_finalize вызывается в деструкторе.
class Statement {
public:
    Statement(sqlite3* db, const char* sql) : db_(db) {
        if (sqlite3_prepare_v2(db, sql, -1, &stmt_, nullptr) != SQLITE_OK) {
            throw SqliteError(db, "prepare");
        }
    }
    ~Statement() { sqlite3_finalize(stmt_); }
    Statement(const Statement&) = delete;
    Statement& operator=(const Statement&) = delete;

    Statement& Bind(int index, std::int64_t value) {
        Check(sqlite3_bind_int64(stmt_, index, value));
        return *this;
    }

    Statement& Bind(int index, const std::string& value) {
        Check(sqlite3_bind_text(stmt_, index, value.c_str(), static_cast<int>(value.size()),
                                SQLITE_TRANSIENT));
        return *this;
    }

    // true — получена очередная строка результата, false — запрос выполнен до конца.
    bool Step() {
        const int code = sqlite3_step(stmt_);
        if (code == SQLITE_ROW) return true;
        if (code == SQLITE_DONE) return false;
        throw SqliteError(db_, "step");
    }

    std::int64_t Int64(int column) const { return sqlite3_column_int64(stmt_, column); }

    std::string Text(int column) const {
        const unsigned char* text = sqlite3_column_text(stmt_, column);
        return text ? reinterpret_cast<const char*>(text) : "";
    }

private:
    void Check(int code) const {
        if (code != SQLITE_OK) throw SqliteError(db_, "bind");
    }

    sqlite3* db_;
    sqlite3_stmt* stmt_ = nullptr;
};

// Таблица подписок. Те же операции, что требует протокол ChatRepository в Python.
class ChatStore {
public:
    explicit ChatStore(const std::string& path) : db_(Open(path)) {
        Execute(
            "CREATE TABLE IF NOT EXISTS chats ("
            "chat_id INTEGER PRIMARY KEY, "
            "group_number TEXT NOT NULL)");
    }

    // Новая беседа и смена группы — одним запросом (UPSERT).
    void SetGroup(std::int64_t chatId, const std::string& group) {
        Statement statement(db_.get(),
                            "INSERT INTO chats (chat_id, group_number) VALUES (?1, ?2) "
                            "ON CONFLICT(chat_id) DO UPDATE SET group_number = excluded.group_number");
        statement.Bind(1, chatId).Bind(2, group).Step();
    }

    std::optional<std::string> GetGroup(std::int64_t chatId) {
        Statement statement(db_.get(), "SELECT group_number FROM chats WHERE chat_id = ?1");
        statement.Bind(1, chatId);
        if (!statement.Step()) return std::nullopt;
        return statement.Text(0);
    }

    void RemoveChat(std::int64_t chatId) {
        Statement statement(db_.get(), "DELETE FROM chats WHERE chat_id = ?1");
        statement.Bind(1, chatId).Step();
    }

    std::vector<Subscription> AllSubscriptions() {
        Statement statement(db_.get(),
                            "SELECT group_number, chat_id FROM chats ORDER BY group_number, chat_id");
        std::vector<Subscription> result;
        while (statement.Step()) {
            result.push_back({statement.Text(0), statement.Int64(1)});
        }
        return result;
    }

private:
    static Connection Open(const std::string& path) {
        sqlite3* raw = nullptr;
        const int code =
            sqlite3_open_v2(path.c_str(), &raw, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, nullptr);
        Connection db(raw, sqlite3_close);
        if (code != SQLITE_OK) {
            throw std::runtime_error("cannot open " + path + ": " +
                                     (raw ? sqlite3_errmsg(raw) : "out of memory"));
        }
        // Бот может запустить несколько chat_store сразу: ждём, пока база освободится.
        sqlite3_busy_timeout(db.get(), kBusyTimeoutMs);
        return db;
    }

    void Execute(const char* sql) {
        char* error = nullptr;
        if (sqlite3_exec(db_.get(), sql, nullptr, nullptr, &error) != SQLITE_OK) {
            const std::string message = error ? error : sqlite3_errmsg(db_.get());
            sqlite3_free(error);
            throw std::runtime_error("exec failed: " + message);
        }
    }

    Connection db_;
};

bool IsDigit(char c) {
    return c >= '0' && c <= '9';
}

std::int64_t ParseChatId(std::string_view text) {
    std::int64_t value = 0;
    const char* end = text.data() + text.size();
    const auto [stop, error] = std::from_chars(text.data(), end, value);
    if (text.empty() || error != std::errc() || stop != end) {
        throw std::runtime_error("chat_id must be an integer");
    }
    return value;
}

std::string ParseGroup(std::string_view text) {
    if (text.size() != 6 || !std::all_of(text.begin(), text.end(), IsDigit)) {
        throw std::runtime_error("group number must contain six digits");
    }
    return std::string(text);
}

// args[0] — файл базы, args[1] — команда, дальше — её аргументы.
// Аргументы проверяются до открытия базы, чтобы ошибка в команде не создавала файл.
int Run(const std::vector<std::string_view>& args) {
    if (args.size() < 2) throw std::runtime_error(kUsage);
    const std::string path(args[0]);
    const std::string_view command = args[1];
    const auto expectArguments = [&](std::size_t count) {
        if (args.size() != count + 2) throw std::runtime_error(kUsage);
    };

    if (command == "init") {
        expectArguments(0);
        ChatStore store(path);
        return 0;
    }
    if (command == "set") {
        expectArguments(2);
        const std::int64_t chatId = ParseChatId(args[2]);
        const std::string group = ParseGroup(args[3]);
        ChatStore(path).SetGroup(chatId, group);
        return 0;
    }
    if (command == "get") {
        expectArguments(1);
        const std::int64_t chatId = ParseChatId(args[2]);
        const std::optional<std::string> group = ChatStore(path).GetGroup(chatId);
        if (!group) return kNotFound;
        std::cout << *group << '\n';
        return 0;
    }
    if (command == "remove") {
        expectArguments(1);
        const std::int64_t chatId = ParseChatId(args[2]);
        ChatStore(path).RemoveChat(chatId);
        return 0;
    }
    if (command == "list") {
        expectArguments(0);
        for (const Subscription& subscription : ChatStore(path).AllSubscriptions()) {
            std::cout << subscription.group << '\t' << subscription.chatId << '\n';
        }
        return 0;
    }
    throw std::runtime_error(kUsage);
}

}  // namespace

int main(int argc, char** argv) {
    try {
        return Run(std::vector<std::string_view>(argv + 1, argv + argc));
    } catch (const std::exception& error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}

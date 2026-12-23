import asyncio
import sqlite3
import subprocess

import pytest

from bot.storage import DEFAULT_STORE_BINARY, CppChatRepository, StorageError

pytestmark = pytest.mark.skipif(
    not DEFAULT_STORE_BINARY.exists(), reason="chat_store не собран: cmake --build cpp_core/build"
)


def run(*args):
    return subprocess.run([str(DEFAULT_STORE_BINARY), *args], capture_output=True, text=True, timeout=10)


@pytest.fixture
def repo(tmp_path):
    repository = CppChatRepository(str(tmp_path / "bot.db"))
    asyncio.run(repository.init())
    return repository


def test_init_twice_keeps_data(repo):
    asyncio.run(repo.set_group(1, "521704"))
    asyncio.run(repo.init())
    assert asyncio.run(repo.get_group(1)) == "521704"


def test_unknown_chat_has_no_group(repo):
    assert asyncio.run(repo.get_group(42)) is None


def test_set_group_creates_and_updates(repo):
    asyncio.run(repo.set_group(-100, "521704"))
    asyncio.run(repo.set_group(-100, "521705"))
    assert asyncio.run(repo.get_group(-100)) == "521705"
    assert asyncio.run(repo.all_subscriptions()) == {"521705": [-100]}


def test_remove_chat(repo):
    asyncio.run(repo.set_group(-100, "521704"))
    asyncio.run(repo.remove_chat(-100))
    asyncio.run(repo.remove_chat(-100))
    assert asyncio.run(repo.get_group(-100)) is None


def test_all_subscriptions_groups_chats(repo):
    for chat_id, group in [(1, "521704"), (2, "521704"), (3, "521705")]:
        asyncio.run(repo.set_group(chat_id, group))
    subscriptions = asyncio.run(repo.all_subscriptions())
    assert sorted(subscriptions["521704"]) == [1, 2]
    assert subscriptions["521705"] == [3]


def test_data_survives_new_repository_object(repo, tmp_path):
    asyncio.run(repo.set_group(7, "521704"))
    again = CppChatRepository(str(tmp_path / "bot.db"))
    assert asyncio.run(again.get_group(7)) == "521704"


def test_keeps_supergroup_ids(repo):
    asyncio.run(repo.set_group(-1001234567890, "521704"))
    assert asyncio.run(repo.all_subscriptions()) == {"521704": [-1001234567890]}


def test_parallel_writes_are_not_lost(repo):
    async def write_all():
        await asyncio.gather(*(repo.set_group(chat_id, "521704") for chat_id in range(20)))

    asyncio.run(write_all())
    assert sorted(asyncio.run(repo.all_subscriptions())["521704"]) == list(range(20))


def test_reads_database_of_previous_version(tmp_path):
    path = tmp_path / "bot.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE chats (chat_id INTEGER PRIMARY KEY, group_number TEXT NOT NULL)")
        db.execute("INSERT INTO chats VALUES (-100, '521704')")
    db.close()
    assert asyncio.run(CppChatRepository(str(path)).get_group(-100)) == "521704"


def test_missing_binary_raises_storage_error(tmp_path):
    repository = CppChatRepository(str(tmp_path / "bot.db"), binary=str(tmp_path / "nope"))
    with pytest.raises(StorageError):
        asyncio.run(repository.get_group(1))


def test_get_unknown_chat_exits_with_code_3(tmp_path):
    result = run(str(tmp_path / "bot.db"), "get", "42")
    assert result.returncode == 3
    assert result.stdout == ""


@pytest.mark.parametrize("args", [
    [],
    ["set", "-100", "52170"],
    ["set", "-100", "52a704"],
    ["set", "abc", "521704"],
    ["get", "1; DROP TABLE chats"],
    ["drop"],
])
def test_rejects_bad_arguments_without_creating_database(tmp_path, args):
    path = tmp_path / "bot.db"
    result = run(str(path), *args)
    assert result.returncode == 1
    assert result.stderr.startswith("ERROR:")
    assert not path.exists()

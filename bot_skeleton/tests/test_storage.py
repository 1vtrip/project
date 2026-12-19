import asyncio

import pytest

from bot.storage import SqliteChatRepository


@pytest.fixture
def repo(tmp_path):
    repository = SqliteChatRepository(str(tmp_path / "bot.db"))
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
    again = SqliteChatRepository(str(tmp_path / "bot.db"))
    assert asyncio.run(again.get_group(7)) == "521704"

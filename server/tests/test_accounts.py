import sqlite3

import pytest

from vedetta.hub.accounts import SESSION_MS, Accounts, verify_password

PASSWORD = "solo per le prove"


@pytest.fixture
def accounts(tmp_path):
    accounts = Accounts(tmp_path / "hub.db")
    accounts.set_user("Anna", PASSWORD)
    yield accounts
    accounts.close()


def test_password(accounts):
    _, stored = accounts.find_user("anna")
    assert verify_password(PASSWORD, stored)
    assert not verify_password(PASSWORD + " ", stored)
    assert not verify_password(PASSWORD, None)
    assert accounts.find_user("bruno") is None


def test_secrets_are_not_stored(accounts, tmp_path):
    user, _ = accounts.find_user("Anna")
    session, (_, key) = accounts.open_session(user, 0), accounts.link_network(user, "Casa")
    with sqlite3.connect(tmp_path / "hub.db") as db:
        content = "\n".join(db.iterdump())
    db.close()
    assert "Anna" in content
    assert not any(secret in content for secret in (PASSWORD, session, key))


def test_sessions_expire_and_close(accounts):
    user, _ = accounts.find_user("Anna")
    token = accounts.open_session(user, 1000)
    assert accounts.user_of_session(token, 1000 + SESSION_MS - 1) == user
    assert accounts.user_of_session(token, 1000 + SESSION_MS) is None
    assert accounts.user_of_session("inventata", 1000) is None and accounts.user_of_session(None, 1000) is None
    accounts.close_session(token)
    assert accounts.user_of_session(token, 1000) is None


def test_new_password_closes_every_session(accounts):
    user, _ = accounts.find_user("Anna")
    token = accounts.open_session(user, 0)
    accounts.set_user("anna", "un'altra per le prove")
    assert accounts.user_of_session(token, 1) is None
    assert accounts.find_user("Anna")[0] == user


def test_linking_again_replaces_the_key(accounts):
    accounts.set_user("Bruno", PASSWORD)
    anna, bruno = accounts.find_user("Anna")[0], accounts.find_user("Bruno")[0]
    first, old = accounts.link_network(anna, "Casa")
    second, new = accounts.link_network(anna, "Casa")
    other, _ = accounts.link_network(bruno, "Casa")
    assert first == second != other
    assert accounts.network_of_token(old) is None and accounts.network_of_token(new) == first
    assert [n.id for n in accounts.networks(anna)] == [first]


def test_user_command(tmp_path, monkeypatch, capsys):
    from vedetta.hub.__main__ import main

    def command(*typed):
        answers = iter(typed)
        monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))
        monkeypatch.setattr("sys.argv", ["vedetta-hub", "--data", str(tmp_path), "user", "Anna"])
        main()

    for typed in (("corta",), (PASSWORD, "diversa ma lunga")):
        with pytest.raises(SystemExit):
            command(*typed)
    command(PASSWORD, PASSWORD)
    accounts = Accounts(tmp_path / "hub.db")
    assert verify_password(PASSWORD, accounts.find_user("Anna")[1])
    accounts.close()
    assert PASSWORD not in capsys.readouterr().out

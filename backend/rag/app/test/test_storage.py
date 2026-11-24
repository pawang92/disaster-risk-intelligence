from types import SimpleNamespace

from backend.rag.app import storage


def test_conversation_storage_is_owner_scoped_and_deletable(tmp_path, monkeypatch):
    database = tmp_path / "rag-test.db"
    monkeypatch.setattr(
        storage,
        "get_settings",
        lambda: SimpleNamespace(
            database_url=f"sqlite:///{database.as_posix()}",
            auto_create_schema=True,
            conversation_retention_days=365,
        ),
    )
    repository = storage.RagStore()
    repository.initialize()
    conversation_id = repository.save_exchange(
        None,
        "What is the source?",
        "See [guide.pdf p.3].",
        [{"source_key": "guide.pdf", "page": 3}],
        owner="analyst-a",
    )

    assert repository.get_conversation(conversation_id, "analyst-a")["messages"][0]["role"] == "user"
    assert repository.get_conversation(conversation_id, "analyst-b") is None
    assert repository.delete_conversation(conversation_id, "analyst-a")
    assert repository.get_conversation(conversation_id, "analyst-a") is None

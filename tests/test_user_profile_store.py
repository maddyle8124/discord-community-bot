from src.services.persona_service import default_profile


def test_save_get_and_opt_out_user_profile(memory_store):
    profile = default_profile(123, "Ca")
    profile["interests"] = ["AI"]

    memory_store.save_user_profile(1, 123, profile)
    loaded = memory_store.get_user_profile(1, 123)

    assert loaded["display_name"] == "Ca"
    assert loaded["interests"] == ["AI"]
    assert loaded["opted_out"] is False

    memory_store.opt_out_user_profile(1, 123, "Ca")
    opted_out = memory_store.get_user_profile(1, 123)

    assert opted_out["opted_out"] is True
    assert opted_out["display_name"] == "Ca"

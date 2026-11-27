def handle_twitch_sources(
    sources: list[dict[str, Any]],
    logins: list[str],
    online: dict[str, dict[str, Any]],
    seen: SeenStore,
    settings: dict[str, Any],
    outbox: list[tuple[str, dict[str, Any]]],
) -> None:
    """Сравнивает «кто в эфире» с seen.json и готовит start/end."""
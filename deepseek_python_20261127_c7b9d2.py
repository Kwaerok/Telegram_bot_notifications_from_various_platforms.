        if platform == "youtube":
            value, name, count = resolve_youtube(text, timeout)
            status = add_source_to_config(config, config_path, "youtube", value, name)
            success = f"✅ {name} · видео в ленте: {count}"
        elif platform == "twitch":
            value, name = resolve_twitch(text, timeout)
            status = add_source_to_config(config, config_path, "twitch", value, name)
            success = f"✅ {name}"
        else:
            value, name, count = resolve_rss(text, timeout)
            status = add_source_to_config(config, config_path, "rss", value, name)
            success = f"✅ {name} · записей: {count}"
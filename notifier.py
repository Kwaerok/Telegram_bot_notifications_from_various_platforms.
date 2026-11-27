    if status == "exists":
        telegram.send(f"☑️ Уже в списке: {name}")
    else:
        telegram.send(success)

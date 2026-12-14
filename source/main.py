"""Lanceur USB stable, hors manifeste OTA."""
if __name__ == "__main__":
    import gc
    gc.collect()
    print("BOOT main", gc.mem_free())
    try:
        from ota_boot import launch
        launch()
    except Exception as error:
        gc.collect()
        print("BOOT STOP", type(error).__name__, gc.mem_free())
        raise

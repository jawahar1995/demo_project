import pytest
def pytest_collection_modifyitems(config, items):
    for item in items:
        if "asyncio" in [m.name for m in item.iter_markers()]:
            continue
        # auto-mark coroutine tests
        import asyncio, inspect
        if inspect.iscoroutinefunction(item.function):
            item.add_marker(pytest.mark.asyncio)

# pytest-asyncio config
def pytest_configure(config):
    config.addinivalue_line("markers", "asyncio: mark test as async")

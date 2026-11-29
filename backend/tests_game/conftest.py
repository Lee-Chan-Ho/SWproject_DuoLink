import pytest


@pytest.fixture(autouse=True)
def default_to_mock(monkeypatch):
    # Normal test runs must never accidentally contact a real GPU/model.
    monkeypatch.setenv('DUOLINK_STORY_MODE', 'mock')

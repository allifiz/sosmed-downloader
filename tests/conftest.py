"""Fixture bersama: controller layar dengan platform palsu dan folder data terisolasi."""
from __future__ import annotations

import time

import pytest

from app.ui import controller as C


@pytest.fixture
def make_ctl(monkeypatch, tmp_path):
    monkeypatch.setenv('APPDATA', str(tmp_path / 'appdata'))
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'localappdata'))

    def factory(fake):
        monkeypatch.setattr(C, 'get_platform', lambda key: fake)
        return C.Controller(settings={})
    return factory


def wait(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    raise AssertionError('kondisi tidak tercapai')

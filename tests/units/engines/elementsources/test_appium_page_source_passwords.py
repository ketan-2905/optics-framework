"""A typed password that reaches an Appium page source: every reader of one writes ``****`` over it.

``AppiumWeb`` masks the page it reads already (#1558), but it sits out the session an iOS ``autoWebview`` or a
``browserName`` capability opens: ``Appium.native_ui_platform()`` is ``None`` there, so
``AppiumWeb._reads_native_screen()`` is ``False`` and these three readers answer instead. What they return is
what ``GET /v1/sessions/{id}/source`` hands a caller and what a saved ``failure_<case>`` page source holds.

The sibling of these cases for a real browser is ``tests/integration/test_typed_password.py``, which is
``black_box`` and drives Chrome. An Appium equivalent would need a device, so these drive the in-process fake
server instead and assert on the readers directly.
"""
import html

import pytest

from optics_framework.engines.drivers.appium_UI_helper import UIHelper
from optics_framework.engines.elementsources.appium_find_element import AppiumFindElement
from optics_framework.engines.elementsources.appium_page_source import AppiumPageSource
from tests.units.fake_appium import AppiumServer, started_driver

WEB_IOS = {"platformName": "iOS", "appium:automationName": "XCUITest", "appium:autoWebview": True}
ANDROID = {"platformName": "Android", "appium:automationName": "UiAutomator2", "appium:appPackage": "in.app"}
IOS = {"platformName": "iOS", "appium:automationName": "XCUITest", "appium:bundleId": "in.app"}

READERS = ("AppiumPageSource", "AppiumFindElement", "UIHelper")
# The second password holds every character XML escapes in an attribute value, which masking has to put back
# escaped when it re-serializes the tree. Borrowed from tests/integration/test_typed_password.py.
PASSWORDS = [pytest.param("Hunter2-Sekret!", id="plain"), pytest.param("Hun\"ter&2<Se>k'ret", id="xml special")]


def dom(typed):
    """A DOM as an Appium web context hands it back, with the typed value written into the attribute."""
    return ('<html><body><form><input name="user" type="text" value="ketan"/>'
            f'<input name="pass" type="password" value="{html.escape(typed, quote=True)}"/></form></body></html>')


def namespaced_dom(typed):
    return ('<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            f'<input name="pass" type="password" value="{html.escape(typed, quote=True)}"/></body></html>')


def uppercase_type_dom(typed):
    """``type`` is case-insensitive in HTML, so a page may spell it any way."""
    return f'<html><body><input name="pass" type="PASSWORD" value="{html.escape(typed, quote=True)}"/></body></html>'


def android_native(typed):
    """An Android hierarchy marks a secure field rather than naming it, and keeps its characters in ``text``."""
    return ('<hierarchy><android.widget.LinearLayout>'
            '<android.widget.EditText resource-id="in.app:id/user" text="ketan" password="false"/>'
            f'<android.widget.EditText resource-id="in.app:id/pin" text="{html.escape(typed, quote=True)}"'
            ' password="true"/></android.widget.LinearLayout></hierarchy>')


def ios_native(typed):
    return ('<AppiumAUT><XCUIElementTypeApplication name="in.app">'
            '<XCUIElementTypeTextField name="user" value="ketan"/>'
            f'<XCUIElementTypeSecureTextField name="pin" value="{html.escape(typed, quote=True)}"/>'
            '</XCUIElementTypeApplication></AppiumAUT>')


SCREENS = [pytest.param(page, id=page.__name__.replace("_", "-"))
           for page in (dom, namespaced_dom, uppercase_type_dom, android_native, ios_native)]

# Nothing to mask: a reader hands these back exactly as the device sent them.
UNTOUCHED = [
    pytest.param('<hierarchy><android.widget.EditText resource-id="in.app:id/pin" text="" password="true"/>'
                 '<android.widget.TextView text="Password"/></hierarchy>', id="empty native field"),
    pytest.param('<html><body><input name="pass" type="password" value=""/></body></html>', id="empty dom field"),
    pytest.param('<hierarchy><android.widget.EditText resource-id="in.app:id/user" text="ketan"/></hierarchy>',
                 id="no secure field"),
]


def reader_for(monkeypatch, name, page, capabilities=WEB_IOS):
    """``name``'s reader of a page source, on a session whose screen is ``page``."""
    driver = started_driver(monkeypatch, AppiumServer(page=page), capabilities)
    return {"AppiumPageSource": AppiumPageSource, "AppiumFindElement": AppiumFindElement,
            "UIHelper": UIHelper}[name](driver)


def shows(text):
    """``text`` as a caller would read it, so a password that only survived escaped still counts."""
    return html.unescape(text)


@pytest.mark.parametrize("screen", SCREENS)
@pytest.mark.parametrize("typed", PASSWORDS)
@pytest.mark.parametrize("reader", READERS)
def test_a_reader_of_a_page_source_masks_a_typed_password(monkeypatch, reader, typed, screen):
    page_source, _ = reader_for(monkeypatch, reader, screen(typed)).get_page_source()
    assert typed not in shows(page_source)
    assert "****" in page_source


@pytest.mark.parametrize("screen", SCREENS)
@pytest.mark.parametrize("typed", PASSWORDS)
@pytest.mark.parametrize("reader", READERS)
def test_the_tree_a_reader_keeps_is_masked_too(monkeypatch, reader, typed, screen):
    """Element rows and generated XPaths are built from ``self.tree``, not from the text that is returned."""
    from lxml import etree

    kept = reader_for(monkeypatch, reader, screen(typed))
    kept.get_page_source()
    assert typed not in shows(etree.tostring(kept.tree, encoding="unicode"))


@pytest.mark.parametrize("page", UNTOUCHED)
@pytest.mark.parametrize("reader", READERS)
def test_a_screen_with_nothing_to_mask_comes_back_as_the_device_sent_it(monkeypatch, reader, page):
    """Masking re-serializes the tree, which rewrites quoting and whitespace, so it must not run for nothing."""
    page_source, _ = reader_for(monkeypatch, reader, page, ANDROID).get_page_source()
    assert page_source == page


@pytest.mark.parametrize("capabilities", [ANDROID, IOS, WEB_IOS], ids=["android", "ios", "ios autowebview"])
def test_masking_leaves_the_rest_of_the_screen_readable(monkeypatch, capabilities):
    """A locator built from another field has to keep working, so only the secure field may change."""
    page_source, _ = reader_for(monkeypatch, "AppiumPageSource", dom("Hunter2"), capabilities).get_page_source()
    assert 'value="ketan"' in page_source
    assert 'name="pass"' in page_source
    assert 'name="user"' in page_source

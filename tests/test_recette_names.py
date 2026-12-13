"""Recette, point 8 : un écran garde le même nom dans le menu, son titre et les liens."""

from pathlib import Path

from atelier.i18n import translate

TEMPLATES = Path(__file__).resolve().parent.parent / "src" / "atelier" / "templates"


def test_plan_has_the_menu_name_everywhere() -> None:
    menu = translate("fr", "nav.day_plan")
    assert translate("fr", "nav.plan") == menu
    assert translate("fr", "plan.title") == menu


def test_issues_page_has_the_menu_name() -> None:
    assert translate("fr", "blockage.title") == translate("fr", "nav.issues")


def test_outage_links_point_to_screens_of_the_menu() -> None:
    chat = (TEMPLATES / "_chat.html").read_text(encoding="utf-8")
    assert "nav.incidents" not in chat
    assert '<a href="/blocages">{{ t("nav.issues") }}</a>' in chat

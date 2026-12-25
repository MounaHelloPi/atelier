"""Couleur et taille choisies dans une liste (tâche 8.18) : la référence est déduite de
l'article, que la boutique le connaisse ou non (ADR 0064)."""

from collections.abc import Iterator
from datetime import datetime
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Article, ProductionOrder, Variant
from atelier.shop import FakeShop
from atelier.variants import article_prefixes, possible_skus, read_reference, sku_part, variant_name
from tests.database import database_url
from tests.owner import login_owner

FORM = {"content-type": "application/x-www-form-urlencoded"}
BLUE, WHITE, CAMEL = "HOOD-MOL-BLEU-48", "HOOD-MOL-BLANC-46", "HOOD-MOL-CAMEL-60"
PIECES = "/ordres/nouveau/articles/1/pieces"


@pytest.fixture
def shop() -> FakeShop:
    return FakeShop(dict.fromkeys([BLUE, WHITE, CAMEL, "H-S"], "active"))


@pytest.fixture
def client(shop: FakeShop) -> Iterator[TestClient]:
    app = create_app(
        database_url=database_url(),
        shop=shop,
        clock=lambda: datetime(2027, 1, 4, 8, 0),
        replan_check_seconds=None,
    )
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.factory = app.state.session_factory  # type: ignore[attr-defined]
        assert post(c, "/ordres/nouveau/articles", ("name", "Hoodie")).status_code == 303
        step = [("operation_id", ""), ("new_operation", "Assemblage"), ("minutes", "1")]
        assert post(c, "/ordres/nouveau/articles/1/fiche", *step).status_code == 303
        yield c


@pytest.fixture
def known(client: TestClient) -> TestClient:
    """L'article a déjà une pièce : le hoodie bleu en 48."""
    with client.factory() as s:  # type: ignore[attr-defined]
        s.add(Variant(article_id=1, sku=BLUE))
        s.commit()
    return client


def post(client: TestClient, url: str, *fields: tuple[str, object]):  # type: ignore[no-untyped-def]
    return client.post(url, content=urlencode(list(fields)), headers=FORM)


def says(page: str, key: str, **params: object) -> bool:
    return str(escape(translate("fr", key, **params))) in page


def line(sku: str, quantity: object) -> list[tuple[str, object]]:
    return [("listed", sku), ("sku", sku), ("quantity", quantity)]


def choice(
    color: str, size: str, quantity: object = "", other_color: str = "", other_size: str = ""
) -> list[tuple[str, object]]:
    return [
        *[("color", color), ("other_color", other_color)],
        *[("size", size), ("other_size", other_size)],
        ("new_quantity", quantity),
    ]


def asked(location: str) -> dict[str, str]:
    query = parse_qs(urlsplit(location).query)
    return dict(zip(query["sku"], query["quantity"], strict=True))


def test_a_reference_is_read_as_a_color_and_a_size() -> None:
    assert variant_name("VEST-MOL-NUIT-50", "fr") == "Bleu nuit, taille 50"
    assert variant_name("HOOD-ECRU-M", "fr") == "Ecru, taille M"
    assert variant_name("H-S", "fr") == "H-S"  # pas de couleur : montrée telle quelle
    assert read_reference("HOOD--48") is None
    assert sku_part("Écru clair") == "ECRUCLAIR"
    assert possible_skus({"HOOD-MOL"}, "NOIR", "50") == ["HOOD-MOL-NOIR-50"]


def test_the_owner_never_sees_a_reference_for_a_known_article(known: TestClient) -> None:
    page = known.get("/ordres/nouveau/articles/1").text
    assert "<b>Bleu, taille 48</b>" in page
    assert 'name="color"' in page and 'name="size"' in page
    assert not says(page, "day.article.reference_help")
    assert "SKU" not in page


def test_a_chosen_color_and_size_go_with_the_order(known: TestClient) -> None:
    response = post(known, PIECES, *line(BLUE, 10), *choice("BLANC", "46", 5))
    assert response.status_code == 303
    assert asked(response.headers["location"]) == {BLUE: "10", WHITE: "5"}
    due = known.get(response.headers["location"]).text
    assert "Blanc, taille 46" in due and "Bleu, taille 48" in due


def test_add_keeps_the_pieces_and_empties_the_lists(known: TestClient) -> None:
    page = post(known, PIECES, *line(BLUE, 10), *choice("BLANC", "46"), ("add", 1))
    assert page.status_code == 200
    assert f'name="listed" value="{WHITE}"' in page.text and 'value="10"' in page.text
    assert '<option value="BLANC" selected' not in page.text
    # Ajoutée puis laissée à zéro : elle n'est pas commandée.
    response = post(known, PIECES, *line(BLUE, 10), *line(WHITE, 0), *choice("", "", "", "x"))
    assert asked(response.headers["location"]) == {BLUE: "10"}
    with known.factory() as s:  # type: ignore[attr-defined]
        assert s.query(ProductionOrder).count() == 0 and s.query(Variant).count() == 1


def test_a_color_or_a_size_missing_from_the_lists_can_be_written(known: TestClient) -> None:
    other = choice("autre", "autre", 3, other_color="Camel", other_size="60")
    response = post(known, PIECES, *line(BLUE, ""), *other)
    assert asked(response.headers["location"]) == {CAMEL: "3"}


@pytest.mark.parametrize(
    ("fields", "key", "params"),
    [
        (choice("BLANC", "", 5), "choose", {}),
        (choice("", "", 5), "choose", {}),
        (choice("autre", "46", 5), "choose", {}),
        (choice("BLEU", "48", 5), "listed", {"variant": "Bleu, taille 48"}),
    ],
)
def test_a_choice_that_cannot_be_ordered_is_explained(
    known: TestClient, fields: list[tuple[str, object]], key: str, params: dict[str, str]
) -> None:
    response = post(known, PIECES, *line(BLUE, 10), *fields)
    assert response.status_code == 422
    assert says(response.text, f"day.article.error.{key}", **params)
    assert '<details class="fallback" open>' in response.text  # le choix reste sous les yeux
    assert 'value="10"' in response.text and 'value="5"' in response.text


def test_shop_down_does_not_stop_an_article_of_the_workshop(
    known: TestClient, shop: FakeShop
) -> None:
    shop.available = False
    response = post(known, PIECES, *line(BLUE, 10), *choice("BLANC", "46", 5))
    assert asked(response.headers["location"]) == {BLUE: "10", WHITE: "5"}


def test_a_new_article_unknown_to_the_shop_is_ordered(client: TestClient, shop: FakeShop) -> None:
    """ADR 0064 : ni référence à écrire, ni article à créer d'abord dans la boutique."""
    page = client.get("/ordres/nouveau/articles/1").text
    assert says(page, "day.article.first_piece") and '<details class="fallback" open>' in page
    added = post(client, PIECES, *choice("ROUGE", "46"), ("add", 1)).text
    red, black = "HOODIE-ROUGE-46", "HOODIE-NOIR-48"
    assert f'name="listed" value="{red}"' in added
    response = post(client, PIECES, *line(red, 4), *choice("NOIR", "48", 5))
    assert asked(response.headers["location"]) == {red: "4", black: "5"}
    order = [*line(red, 4), *line(black, 5), ("due_date", "2027-01-20")]
    assert post(client, "/ordres/nouveau/articles/1/commande", *order).status_code == 303
    with client.factory() as s:  # type: ignore[attr-defined]
        assert {v.sku for v in s.query(Variant)} == {red, black}


def test_the_reference_of_a_new_article_comes_from_its_name(known: TestClient) -> None:
    with known.factory() as s:  # type: ignore[attr-defined]
        names = ["Robe d'été", "فستان", "Hood mol", "Pantalon très large pour le grand froid"]
        articles = [Article(name=name) for name in names]
        s.add_all(articles)
        s.flush()
        dress, arabic, same, long = (article_prefixes(s, a) for a in articles)
        assert dress == {"ROBE-DETE"}
        assert arabic == {f"ARTICLE-{articles[1].id}"}
        assert same == {f"HOOD-MOL-{articles[2].id}"}  # HOOD-MOL est déjà au hoodie
        assert all(len(prefix) <= 30 and not prefix.endswith("-") for prefix in long)


def test_an_article_already_in_the_shop_keeps_its_reference(client: TestClient) -> None:
    assert says(client.get("/ordres/nouveau/articles/1").text, "day.article.in_shop")
    page = post(client, PIECES, ("sku", BLUE), ("quantity", 10), ("add", 1)).text
    assert "<b>Bleu, taille 48</b>" in page
    assert not says(page, "day.article.reference_help")
    # Les autres couleurs suivent la référence de la boutique, même si elle ne les a pas.
    response = post(client, PIECES, *line(BLUE, 10), *choice("ROUGE", "46", 2))
    assert asked(response.headers["location"]) == {BLUE: "10", "HOOD-MOL-ROUGE-46": "2"}
    wrong = post(client, PIECES, ("sku", "HOOD-MOL-BLUE-48"), ("quantity", 1), ("add", 1))
    assert wrong.status_code == 422
    assert says(wrong.text, "form.error.unknown_reference", skus="HOOD-MOL-BLUE-48")
    assert 'value="HOOD-MOL-BLUE-48"' in wrong.text  # à corriger dans son champ


def test_the_order_form_offers_the_known_pieces(known: TestClient) -> None:
    page = known.get("/ordres").text
    assert f'<option value="{BLUE}">Bleu, taille 48</option>' in page
    assert '<input name="sku"' not in page

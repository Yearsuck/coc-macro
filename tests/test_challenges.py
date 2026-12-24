from cocmacro import challenges as ch


def parse(text):
    return ch.parse(text)


def test_loot_in_multiplayer():
    got = parse("Reúne 800000 de oro en batallas multijugador.")
    assert (got.kind, got.village, got.amount) == ("loot", "main", 800000)


def test_loot_survives_ocr_noise_and_line_breaks():
    got = parse("Reune 1 000 000 de elixir oscuro en batallas\nmultljugador")
    assert (got.kind, got.village, got.amount) == ("loot", "main", 1000000)


def test_destroy_structures():
    got = parse("Destruye 300 estructuras en batallas multijugador.")
    assert (got.kind, got.village, got.amount) == ("structures", "main", 300)


def test_builder_base_building():
    got = parse("Destruye Puesto de guardia en batallas del constructor (x2).")
    assert (got.kind, got.village) == ("building", "builder")


def test_destruction_percent_in_multiplayer_is_not_taken():
    got = parse("Consigue un 80 % de destrucción en batallas multijugador.")
    assert got is None          # in multiplayer it would rarely come


def test_stars():
    got = parse("Consigue 5 estrellas en batallas multijugador.")
    assert (got.kind, got.village, got.amount) == ("stars", "main", 5)


def test_timed_stars_are_not_supported():
    assert parse("Consigue 3 estrellas en batallas del constructor. Solo cuentan las estrellas "
                 "ganadas en los primeros 60 segundos.") is None


def test_challenges_that_need_a_unit_are_not_supported():
    assert parse("Gana 1 estrella usando al menos 1 Hechizo de Furia en 1 batalla multijugador.") is None


def test_unknown_text_is_not_supported():
    assert parse("EqpezaR") is None
    assert parse("") is None


def test_loot_goes_first_and_equal_kinds_keep_board_order():
    offers = [("Destruye 300 estructuras en batallas multijugador.", 600),
              ("Reúne 800000 de elixir en batallas multijugador.", 150),
              ("Reúne 800000 de oro en batallas multijugador.", 300),
              ("Destruye Laboratorio astral en batallas del constructor (x2).", 200)]
    ranked = sorted(offers, key=lambda o: ch.priority(ch.parse(o[0])))
    assert [o[1] for o in ranked] == [150, 300, 600, 200]


def test_the_games_font_as_the_ocr_reads_it():
    got = parse("Desbruge Laboraborio asbral en baballas del consbrucbor (x2).")
    assert (got.kind, got.village) == ("building", "builder")
    assert parse("Reúne 800000 de oro en baballas rrwlbjugador.").amount == 800000
    assert parse("Gana 1 esbrella usando al menos 1 Hechizo de Puria en 1 baballa mulbjugador.") is None
    got = parse("Desbruge 300 esbrucburas en baballas mulbjugador.")
    assert (got.kind, got.amount) == ("structures", 300)
    assert parse("Desbruge 300 esbrucburas en baballas mulbüugador.").kind == "structures"
    got = parse("Reúne 3 esbrellas en baballas mulbjugador.")
    assert (got.kind, got.amount) == ("stars", 3)


def test_resources_of_either_village_go_before_anything_else():
    builder = parse("Reúne 500000 de oro en batallas del constructor.")
    structures = parse("Destruye 300 estructuras en batallas multijugador.")
    assert ch.priority(builder) < ch.priority(structures)

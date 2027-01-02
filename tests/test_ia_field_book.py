"""Captured ability import is a data-only boundary for offline IA field checks.

Use invented records to test literal parsing and rejection. Nothing here
evaluates Lua or reads an installed add-on or a real player's journal.
"""
import hashlib
import unittest

from scripts.ia_field.book import read_book


def fixture(ability='name="Bolt",costMana=5,rangeMax=20', extra=""):
    return ('RiftTaxiJournal = {version=2, player={name="Private", calling="mage", mana=61},'
            ' abilities={example={id="example",'+ability+'}}, changes={{at=1e-2}},'+extra+'}').encode()


class BookTests(unittest.TestCase):
    def test_only_ability_facts_survive_the_literal_import(self):
        source = fixture(r'name="Bolt",description="Deals 50 damage.\nMore.",target="stale",costMana=5')
        book = read_book(source)
        self.assertEqual((book.calling, book.resource), ("mage", "mana"))
        self.assertEqual(book.sha256, hashlib.sha256(source).hexdigest())
        self.assertEqual(book.abilities, {"example": dict(id="example", name="Bolt",
                                                           description="Deals 50 damage.\nMore.",
                                                           costMana=5)})
        self.assertNotIn("Private", repr(book))

    def test_ignore_ambiguous_names_even_when_a_duplicate_was_passive(self):
        with self.assertRaises(ValueError):
            read_book(fixture('name="Bolt",ambiguous=true'))

    def test_keep_exclusion_flags_until_the_actual_client_filters_the_book(self):
        # The imported name can make a different skill ambiguous even
        # when this particular ID cannot be used on its own.
        for flag in ("passive", "autoattack", "positioned", "continuous", "stealthRequired"):
            with self.subTest(flag=flag):
                book = read_book(fixture(f'name="Bolt",{flag}=true'))
                self.assertIs(book.abilities["example"][flag], True)

    def test_invalid_readiness_or_costs_cannot_enable_a_spell(self):
        for field in ("ambiguous=0", 'passive="false"', "costPower=-1", "cooldown=-2",
                      "castingTime=-1", "rangeMin=-2", "rangeMin=9,rangeMax=7",
                      "focusMin=4,focusMax=2"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                read_book(fixture('name="Bolt",'+field))

    def test_partial_ambiguity_does_not_make_its_twin_selectable(self):
        # A damaged flag on just one of two names must not leave the
        # other available after the importer drops the first.
        duplicate = (b', twin={id="twin",name="BOLT",ambiguous=true}')
        with self.assertRaises(ValueError):
            read_book(fixture().replace(b'}}, changes', b'}'+duplicate+b'}, changes'))

    def test_refuse_code_bad_types_and_hostile_or_incomplete_literals(self):
        for bad in (fixture()+b" return 1", fixture("name=unknown()"), fixture("name=1"),
                    fixture('name="Bolt", id="different"'), fixture('name="Bolt",rangeMax=1e999'),
                    fixture(extra="x={"*50+"}"*50), fixture()[:-1], b"x"*2_000_001,
                    fixture().replace(b"RiftTaxiJournal", b"AnotherVariable")):
            with self.subTest(tail=bad[-38:]), self.assertRaises(ValueError):
                read_book(bad)

from __future__ import annotations

# pyright: reportMissingImports=false

import tempfile
import unittest
from pathlib import Path

from src.models import Message, PropertyListing
from src.storage.database import DatabaseManager, init_database
from src.storage.repositories import MessageRepository, PropertyListingRepository


class PropertyListingRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "properties.db"
        init_database(database_path=self.database_path)
        db_manager = DatabaseManager(database_path=self.database_path)
        self.listings = PropertyListingRepository(db_manager)
        self.messages = MessageRepository(db_manager)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_property_listing_crud(self) -> None:
        created = self.listings.create(
            PropertyListing(
                external_listing_id="listing-ext-001",
                title="T2 proche metro",
                city="Lyon",
                postal_code="69003",
                address="12 Rue de Marseille",
                rent_amount=820.0,
                charges_amount=60.0,
                area_sqm=42.5,
                rooms=2,
                furnished=True,
                availability_date="2026-04-01",
                status="active",
                metadata={"source": "manual", "score": 0.88},
            )
        )

        self.assertEqual(created.title, "T2 proche metro")
        self.assertEqual(created.address, "12 Rue de Marseille")
        self.assertEqual(created.area_sqm, 42.5)
        self.assertEqual(created.rent_amount, 820.0)
        self.assertEqual(created.status, "active")
        self.assertEqual(created.metadata.get("source"), "manual")
        self.assertTrue(created.furnished)

        by_external = self.listings.get_by_external_id("listing-ext-001")
        self.assertIsNotNone(by_external)
        assert by_external is not None
        self.assertEqual(by_external.id, created.id)

        updated = self.listings.update_fields(
            created.id,
            status="paused",
            rent_amount=800.0,
            furnished=False,
            metadata={"source": "sync", "score": 0.91},
        )
        self.assertIsNotNone(updated)
        assert updated is not None
        self.assertEqual(updated.status, "paused")
        self.assertEqual(updated.rent_amount, 800.0)
        self.assertFalse(updated.furnished)
        self.assertEqual(updated.metadata.get("source"), "sync")

        paused_list = self.listings.list_listings(status="paused")
        self.assertEqual(len(paused_list), 1)
        self.assertEqual(paused_list[0].id, created.id)

        self.assertTrue(self.listings.delete(created.id))
        self.assertIsNone(self.listings.get_by_id(created.id))

    def test_message_association_retrieval(self) -> None:
        listing = self.listings.create(
            PropertyListing(
                external_listing_id="listing-ext-002",
                title="Studio meuble",
                address="8 Rue Victor Hugo",
                city="Lille",
                area_sqm=28.0,
                rent_amount=610.0,
                status="active",
                metadata={"channel": "import"},
            )
        )

        message = self.messages.create(
            Message(
                external_message_id="msg-ext-300",
                thread_id="thread-prop-1",
                sender_name="Nora",
                raw_text="Bonjour, le studio est-il toujours disponible ?",
            )
        )

        linked = self.listings.attach_to_message(message.id, listing.id)
        self.assertTrue(linked)

        listing_for_message = self.listings.get_for_message(message.id)
        self.assertIsNotNone(listing_for_message)
        assert listing_for_message is not None
        self.assertEqual(listing_for_message.id, listing.id)

        associated_messages = self.listings.list_message_associations(listing.id)
        self.assertEqual(len(associated_messages), 1)
        self.assertEqual(associated_messages[0].id, message.id)
        self.assertEqual(associated_messages[0].property_listing_id, listing.id)

        self.assertTrue(self.listings.attach_to_message(message.id, None))
        self.assertIsNone(self.listings.get_for_message(message.id))
        self.assertEqual(len(self.listings.list_message_associations(listing.id)), 0)


if __name__ == "__main__":
    unittest.main()

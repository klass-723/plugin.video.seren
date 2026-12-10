import datetime
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import kodi_stubs  # noqa: E402  must come before resources.lib imports

from resources.lib.database import trakt_sync  # noqa: E402
from resources.lib.database.trakt_sync import activities  # noqa: E402
from resources.lib.indexers import trakt  # noqa: E402
from resources.lib.modules.metadataHandler import MetadataHandler  # noqa: E402

g = kodi_stubs.g

NOW = "2026-12-10T12:00:00"


def _show(trakt_id, aired_episodes):
    return {"trakt_id": trakt_id, "trakt_object": {"info": {"trakt_id": trakt_id, "aired_episodes": aired_episodes}}}


class UnstoredAiredEpisodesTest(unittest.TestCase):
    def setUp(self):
        g.reset()
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE episodes (trakt_show_id INTEGER, season INTEGER, number INTEGER, air_date TEXT)")
        self.database = object.__new__(trakt_sync.TraktSyncDatabase)
        self.database.fetchall = lambda query: [dict(row) for row in self.db.execute(query).fetchall()]

    def _store_episodes(self, trakt_show_id, count, season=1):
        self.db.executemany(
            "INSERT INTO episodes VALUES (?, ?, ?, ?)",
            [(trakt_show_id, season, number, "2026-01-01T00:00:00") for number in range(1, count + 1)],
        )

    def _to_mill(self, *shows):
        return self.database._shows_with_unstored_aired_episodes(list(shows), NOW)

    def test_new_episode_of_caught_up_show_is_milled(self):
        self._store_episodes(1, 8)
        self.assertEqual(self._to_mill(_show(1, 9)), {1})

    def test_new_season_is_milled(self):
        self._store_episodes(1, 10)
        self.assertEqual(self._to_mill(_show(1, 13)), {1})

    def test_up_to_date_show_is_not_milled(self):
        self._store_episodes(1, 8)
        self.assertEqual(self._to_mill(_show(1, 8)), set())

    def test_specials_and_unaired_episodes_are_not_counted_as_stored(self):
        self._store_episodes(1, 8)
        self._store_episodes(1, 3, season=0)
        self.db.execute("INSERT INTO episodes VALUES (1, 1, 9, '2099-01-01T00:00:00')")
        self.assertEqual(self._to_mill(_show(1, 9)), {1})

    def test_gap_milling_cannot_close_is_only_milled_once_per_count(self):
        self._store_episodes(1, 741)
        self.assertEqual(self._to_mill(_show(1, 743)), {1})
        self.assertEqual(self._to_mill(_show(1, 743)), set())
        self.assertEqual(self._to_mill(_show(1, 744)), {1})

    def test_show_without_aired_count_is_ignored(self):
        self.assertEqual(self._to_mill({"trakt_id": 1, "trakt_object": {"info": {"trakt_id": 1}}}), set())
        self.assertEqual(self._to_mill(), set())


class WatchedShowsRefreshTest(unittest.TestCase):
    def _due(self, shows_watched):
        database = object.__new__(activities.TraktSyncDatabase)
        database.activities = {"shows_watched": shows_watched}
        return database._watched_shows_refresh_due()

    @staticmethod
    def _ago(hours):
        return (datetime.datetime.utcnow() - datetime.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")

    def test_recent_refresh_is_not_due(self):
        self.assertFalse(self._due(self._ago(1)))

    def test_refresh_is_due_after_interval(self):
        self.assertTrue(self._due(self._ago(13)))

    def test_never_synced_is_due(self):
        self.assertTrue(self._due("1970-01-01T00:00:00"))


class ShowNormalizationTest(unittest.TestCase):
    def test_watched_shows_keep_aired_episodes(self):
        g.reset()
        item = {
            "plays": 10,
            "last_watched_at": "2026-12-02T02:15:00.000Z",
            "last_updated_at": "2026-12-02T02:15:00.000Z",
            "show": {"title": "Below Deck", "ids": {"trakt": 49722}, "status": "returning series", "aired_episodes": 197},
            "seasons": [],
        }
        [show] = trakt.TraktAPI()._handle_response([item])
        self.assertEqual(MetadataHandler.get_trakt_info(show, "aired_episodes"), 197)


if __name__ == "__main__":
    unittest.main()

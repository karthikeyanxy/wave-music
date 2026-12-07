from django.core.management.base import BaseCommand, CommandError
from music.youtube import search_ytmusic, search_data_api, import_songs

class Command(BaseCommand):
    help = "Search YouTube Music (or the official YouTube Data API) and import songs into Wave"
    def add_arguments(self, parser):
        parser.add_argument("query", help="Search text, e.g. \"Olivia Rodrigo\"")
        parser.add_argument("--mood", default="chill", help="Wave mood for imported songs (chill, party, romance, ...)")
        parser.add_argument("--limit", type=int, default=10)
        parser.add_argument("--source", choices=["ytmusic", "dataapi"], default="ytmusic",
                            help="ytmusic = YouTube Music search (no key); dataapi = official YouTube Data API (needs YOUTUBE_API_KEY)")
    def handle(self, *args, **opts):
        try:
            results = search_ytmusic(opts["query"], opts["limit"]) if opts["source"] == "ytmusic" else search_data_api(opts["query"], opts["limit"])
        except Exception as exc:
            raise CommandError(str(exc))
        if not results:
            self.stdout.write("No results found.")
            return
        for r in results:
            self.stdout.write(f"  {r['title']} - {r['artist']} ({r['youtube_id']})")
        created, updated = import_songs(results, mood=opts["mood"])
        self.stdout.write(self.style.SUCCESS(f"Imported: {created} new, {updated} updated. They now play through the YouTube embed player."))

import datetime
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

# CI runs npm test before installing the external Python service clients.
for name in ("requests", "bs4", "openai", "fal_client"):
    sys.modules[name] = types.ModuleType(name)
sys.modules["bs4"].BeautifulSoup = object
sys.modules["openai"].OpenAI = object
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import generate_content as bot
from editorial_checks import approved_review, valid_article, valid_event, duplicate_event

TODAY = datetime.date(2026, 12, 22)
SOURCE = {"title": "Premios de Benalup", "url": "https://www.diariodecadiz.es/cadiz/premios-benalup.html",
          "text": "Restaurante Tato ganó el premio a la tapa más elaborada. Fairplay Golf & Spa Resort obtuvo el premio a la más sabrosa. Las XV Jornadas se celebraron del 4 al 6 de diciembre de 2026. La asociación anunció los resultados y el Ayuntamiento publicó la clasificación."}
EVENT_SOURCE = {"title": "Visita guiada", "url": "https://institucional.cadiz.es/node/40274",
                "text": "El Ayuntamiento de Cádiz organiza una visita guiada el domingo 27 de diciembre de 2026 en el Museo de Cádiz. La actividad comienza a las 12:00. El acceso es gratuito con reserva previa y un máximo de veinticinco personas. Se requiere consultar el programa oficial antes de acudir."}
ARTICLE = {"slug":"premios-benalup","section":"gastronomia","date":"2026-12-22",
           "publishedAt":"2026-12-22T09:00:00Z","sourceUrl":SOURCE["url"],"image_prompt":"Illustration",
           "es":{"title":"Tato gana","excerpt":"Premios de Benalup","body":"Tato ganó la tapa más elaborada."},
           "en":{"title":"Tato wins","excerpt":"Benalup awards","body":"Tato won the most elaborate tapa."}}
EVENT = {"slug":"visita-museo","title_es":"Visita guiada","title_en":"Guided visit","description_es":"Reserva previa.",
         "description_en":"Advance registration.","location_es":"Museo de Cádiz","location_en":"Museum of Cádiz",
         "organizer":"Ayuntamiento de Cádiz","startDate":"2026-12-27","endDate":"2026-12-27",
         "startTime":"12:00","category":"agenda"}

class EditorialGate(unittest.TestCase):
    def test_title_and_url_are_not_evidence(self):
        self.assertFalse(valid_article(ARTICLE, {"title":SOURCE["title"],"url":SOURCE["url"]}))
        self.assertFalse(valid_article(ARTICLE, None))
        self.assertTrue(valid_article(ARTICLE, SOURCE))
        broken = dict(ARTICLE, es=dict(ARTICLE["es"], body="El [Restaurante XYZ] ganó."))
        self.assertFalse(valid_article(broken, SOURCE))
        self.assertFalse(approved_review({"approved":True,"evidence":["Restaurante XYZ ganó el premio"]}, SOURCE))
        self.assertFalse(approved_review({"approved":False,"evidence":["Restaurante Tato ganó el premio"]}, SOURCE))
        self.assertTrue(approved_review({"approved":True,"evidence":["Restaurante Tato ganó el premio"]}, SOURCE))

    def test_events_require_official_source_and_dates(self):
        self.assertFalse(valid_event(EVENT, SOURCE, TODAY))
        self.assertFalse(valid_event(dict(EVENT, startDate="2027-02-30"), EVENT_SOURCE, TODAY))
        self.assertFalse(valid_event(dict(EVENT, organizer=""), EVENT_SOURCE, TODAY))
        self.assertTrue(valid_event(EVENT, EVENT_SOURCE, TODAY))
        duplicate = {"events":[{"slug":"festival-otro","title":{"es":EVENT["title_es"]},
                                "locationName":{"es":EVENT["location_es"]},"startDate":"2027-03-01"}]}
        self.assertTrue(duplicate_event(duplicate, EVENT, EVENT_SOURCE))

    def test_main_skips_generation_and_images_without_source(self):
        with patch.object(bot, "clean_expired_events"), patch.object(bot, "next_section", return_value="gastronomia"), \
             patch.object(bot, "fetch_news", return_value=None), patch.object(bot, "hold_draft") as hold, \
             patch.object(bot, "generate_article") as gen, patch.object(bot, "generate_image") as img, \
             patch.object(bot, "write_markdown") as write, tempfile.TemporaryDirectory() as d:
            with patch.object(bot,"IMAGES_DIR",Path(d)/"images"),patch.object(bot,"EVENTS_IMAGES_DIR",Path(d)/"events"):
                bot.main()
        hold.assert_called_once()
        gen.assert_not_called(); img.assert_not_called(); write.assert_not_called()

    def test_bilingual_review_failure_never_commits_or_pays_for_image(self):
        with patch.object(bot, "clean_expired_events"), patch.object(bot, "next_section", return_value="gastronomia"), \
             patch.object(bot, "fetch_news", return_value=SOURCE), patch.object(bot, "generate_article", return_value=ARTICLE), \
             patch.object(bot, "review_content", return_value=False) as review, patch.object(bot, "hold_draft") as hold, \
             patch.object(bot, "generate_image") as img, patch.object(bot, "write_markdown") as write, tempfile.TemporaryDirectory() as d:
            with patch.object(bot,"IMAGES_DIR",Path(d)/"images"),patch.object(bot,"EVENTS_IMAGES_DIR",Path(d)/"events"):
                bot.main()
        review.assert_called_once(); hold.assert_called_once()
        img.assert_not_called(); write.assert_not_called()

    def test_unverified_event_cannot_reach_public_agenda(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); events=root/"events.json"; events.write_text('{"events":[]}')
            with patch.object(bot,"IMAGES_DIR",root/"images"),patch.object(bot,"EVENTS_IMAGES_DIR",root/"event-images"), \
                 patch.object(bot,"EVENTS_FILE",events),patch.object(bot,"next_section",return_value="agenda"), \
                 patch.object(bot,"fetch_news",return_value=EVENT_SOURCE),patch.object(bot,"generate_event",return_value=EVENT), \
                 patch.object(bot,"review_content",return_value=False),patch.object(bot,"hold_draft") as hold, \
                 patch.object(bot,"add_event") as add,patch.object(bot,"local_today",return_value=TODAY):
                bot.main()
            hold.assert_called_once(); add.assert_not_called()
            self.assertEqual(json.loads(events.read_text())["events"],[])

    def test_verified_article_writes_both_languages_and_cites_same_source(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); es=root/"es"; en=root/"en"; es.mkdir(); en.mkdir()
            with patch.object(bot,"ARTICLES_ES",es),patch.object(bot,"ARTICLES_EN",en):
                bot.write_markdown(ARTICLE,None)
                files=[next(es.glob("*.md")),next(en.glob("*.md"))]
                for f in files:
                    self.assertIn(SOURCE["url"],f.read_text())
                self.assertIn("Tato ganó",files[0].read_text())
                self.assertIn("Tato won",files[1].read_text())

    def test_drafts_stay_outside_public_article_collection(self):
        with tempfile.TemporaryDirectory() as d:
            state=Path(d)/"bot_state.json"; state.write_text(json.dumps({"lastSection":"turismo","legacyEventDrafts":[{"id":"old"}]}))
            with patch.object(bot,"BOT_STATE_FILE",state):
                bot.hold_draft("gastronomia",SOURCE,"evidence insufficient",ARTICLE)
            saved=json.loads(state.read_text())
            self.assertEqual(saved["pendingReview"][0]["status"],"pending_review")
            self.assertEqual(saved["legacyEventDrafts"][0]["id"],"old")
            self.assertEqual(saved["lastSection"],"gastronomia")

if __name__ == "__main__":
    unittest.main()

import json
import os
import sqlite3
import time
import urllib.request
from typing import Dict, List, Optional, Tuple

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache.db")
ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
PROXY_URL = "http://127.0.0.1:10809"
CACHE_TTL = 24 * 3600

OPENDOTA_BASE = "https://api.opendota.com/api"
CDN_ITEM_ICON = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/items/{slug}.png"

DEFAULT_BUILDS: Dict[str, Dict] = {
    "npc_dota_hero_antimage": {
        "name": "Anti-Mage",
        "items": ["Power Treads", "Battle Fury", "Manta Style", "Abyssal Blade", "Butterfly"],
        "skills": "Q > W > E > W > W > R > W > E > E > E > R",
        "divine": {"kills": 8, "deaths": 3, "assists": 7, "lh": 310, "dn": 14, "nw": 21000, "gpm": 680, "xpm": 760},
    },
    "npc_dota_hero_juggernaut": {
        "name": "Juggernaut",
        "items": ["Phase Boots", "Maelstrom", "Manta Style", "Aghanim's Scepter", "Butterfly"],
        "skills": "Q > E > Q > W > Q > R > Q > E > E > E > R",
        "divine": {"kills": 7, "deaths": 4, "assists": 10, "lh": 265, "dn": 12, "nw": 18500, "gpm": 610, "xpm": 690},
    },
    "npc_dota_hero_invoker": {
        "name": "Invoker",
        "items": ["Hand of Midas", "Boots of Travel", "Aghanim's Scepter", "Black King Bar", "Scythe of Vyse"],
        "skills": "W > Q > W > E > W > E > W > E > Q > E",
        "divine": {"kills": 8, "deaths": 4, "assists": 13, "lh": 215, "dn": 18, "nw": 17500, "gpm": 580, "xpm": 710},
    },
    "npc_dota_hero_axe": {
        "name": "Axe",
        "items": ["Phase Boots", "Vanguard", "Blink Dagger", "Blade Mail", "Black King Bar"],
        "skills": "E > W > E > Q > E > R > Q > Q > Q > R",
        "divine": {"kills": 7, "deaths": 5, "assists": 14, "lh": 185, "dn": 8, "nw": 15500, "gpm": 510, "xpm": 610},
    },
}

DEFAULT_DIVINE = {"kills": 7, "deaths": 4, "assists": 10, "lh": 195, "dn": 10, "nw": 16000, "gpm": 540, "xpm": 630}

# Нормализация отображаемых имён предметов в slug CDN Valve
ITEM_NAME_TO_SLUG_OVERRIDE: Dict[str, str] = {
    "power treads": "power_treads",
    "phase boots": "phase_boots",
    "arcane boots": "arcane_boots",
    "boots of travel": "travel_boots",
    "boots of speed": "boots",
    "battle fury": "bfury",
    "manta style": "manta",
    "black king bar": "black_king_bar",
    "bkb": "black_king_bar",
    "abyssal blade": "abyssal_blade",
    "butterfly": "butterfly",
    "aghanim's scepter": "ultimate_scepter",
    "aghanim's shard": "aghanims_shard",
    "scythe of vyse": "sheepstick",
    "hex": "sheepstick",
    "monkey king bar": "monkey_king_bar",
    "mkb": "monkey_king_bar",
    "silver edge": "silver_edge",
    "spirit vessel": "spirit_vessel",
    "eul's scepter": "cyclone",
    "eul's": "cyclone",
    "linken's sphere": "sphere",
    "linken's": "sphere",
    "linken": "sphere",
    "force staff": "force_staff",
    "blink dagger": "blink",
    "overwhelming blink": "overwhelming_blink",
    "swift blink": "swift_blink",
    "lotus orb": "lotus_orb",
    "ghost scepter": "ghost",
    "glimmer cape": "glimmer_cape",
    "blade mail": "blade_mail",
    "heaven's halberd": "heavens_halberd",
    "halberd": "heavens_halberd",
    "eye of skadi": "skadi",
    "pipe of insight": "pipe",
    "pipe": "pipe",
    "crimson guard": "crimson_guard",
    "crimson": "crimson_guard",
    "shiva's guard": "shivas_guard",
    "shiva's": "shivas_guard",
    "refresher orb": "refresher",
    "octarine core": "octarine_core",
    "witch blade": "witch_blade",
    "maelstrom": "maelstrom",
    "mjollnir": "mjollnir",
    "hand of midas": "hand_of_midas",
    "magic wand": "magic_wand",
    "magic stick": "magic_stick",
    "quelling blade": "quelling_blade",
    "null talisman": "null_talisman",
    "wraith band": "wraith_band",
    "bracer": "bracer",
    "bottle": "bottle",
    "vanguard": "vanguard",
    "chainmail": "chainmail",
    "tango": "tango",
    "cornucopia": "cornucopia",
    "nullifier": "nullifier",
    "satanic": "satanic",
    "aeon disk": "aeon_disk",
    "solar crest": "solar_crest",
    "orchid malevolence": "orchid",
    "orchid": "orchid",
    "bloodthorn": "bloodthorn",
    "daedalus": "greater_crit",
    "sentry / gem": "ward_sentry",
    "sentry / dust / aeon": "ward_sentry",
    "tp / linken's": "tpscroll",
    "smoke of deceit": "smoke_of_deceit",
    "blood grenade": "blood_grenade",
    "sentry/observer wards": "ward_observer",
    "shadow blade": "invis_sword",
    "heart of tarrasque": "heart",
    "desolator": "desolator",
    "hurricane pike": "hurricane_pike",
    "dragon lance": "dragon_lance",
    "diffusal blade": "diffusal_blade",
    "disperser": "disperser",
    "echo sabre": "echo_sabre",
    "harpoon": "harpoon",
    "radiance": "radiance",
    "armlet of mordiggian": "armlet",
    "assault cuirass": "assault",
    "kaya and sange": "kaya_and_sange",
    "sange and yasha": "sange_and_yasha",
    "yasha and kaya": "yasha_and_kaya",
    "gleipnir": "gungir",
    "eternal shroud": "eternal_shroud",
    "mage slayer": "mage_slayer",
    "phylactery": "phylactery",
    "khanda": "khanda",
    "parasma": "devastator",
    "wind waker": "wind_waker",
    "guardian greaves": "guardian_greaves",
    "mekansm": "mekansm",
    "boots of bearing": "boots_of_bearing",
    "drum of endurance": "ancient_janggo",
    "pavise": "pavise",
    "aether lens": "aether_lens",
    "rod of atos": "rod_of_atos",
    "vladmir's offering": "vladmir",
    "dagon": "dagon",
}


def item_name_to_slug(name: str) -> str:
    clean = name.strip().lower()
    if "/" in clean:
        clean = clean.split("/")[0].strip()
    if clean in ITEM_NAME_TO_SLUG_OVERRIDE:
        return ITEM_NAME_TO_SLUG_OVERRIDE[clean]
    for k, v in ITEM_NAME_TO_SLUG_OVERRIDE.items():
        if k in clean:
            return v
    return clean.replace("'", "").replace("-", "_").replace(" ", "_")


def _build_opener() -> urllib.request.OpenerDirector:
    if PROXY_URL:
        handler = urllib.request.ProxyHandler({"http": PROXY_URL, "https": PROXY_URL})
        return urllib.request.build_opener(handler)
    return urllib.request.build_opener()


class OpenDotaCache:
    """Локальный SQLite-кэш OpenDota (герои, контрпики, itemPopularity, иконки)."""

    def __init__(self, db_path: str = DB_PATH, icon_dir: str = ICON_DIR):
        self.db_path = db_path
        self.icon_dir = icon_dir
        os.makedirs(self.icon_dir, exist_ok=True)
        self._opener = _build_opener()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=10.0)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS heroes (
                    id INTEGER PRIMARY KEY,
                    name TEXT UNIQUE,
                    localized_name TEXT,
                    updated_at REAL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS matchups (
                    hero_id INTEGER PRIMARY KEY,
                    data_json TEXT,
                    updated_at REAL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS item_popularity (
                    hero_id INTEGER PRIMARY KEY,
                    data_json TEXT,
                    updated_at REAL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS items_meta (
                    id INTEGER PRIMARY KEY,
                    key_name TEXT,
                    display_name TEXT,
                    updated_at REAL
                )
                """
            )

    def _fetch_json(self, url: str, timeout: float = 8.0):
        req = urllib.request.Request(url, headers={"User-Agent": "Dota2PlusOverlay/2.0"})
        with self._opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    # --- Герои ---
    def ensure_heroes(self, allow_network: bool = True) -> None:
        now = time.time()
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*), MIN(updated_at) FROM heroes").fetchone()
            count, min_ts = row if row else (0, None)
            if count and min_ts and (now - min_ts < CACHE_TTL):
                return
        if not allow_network:
            return
        try:
            data = self._fetch_json(f"{OPENDOTA_BASE}/heroes")
            if isinstance(data, list) and data:
                with self._connect() as conn:
                    conn.executemany(
                        "INSERT OR REPLACE INTO heroes (id, name, localized_name, updated_at) VALUES (?, ?, ?, ?)",
                        [(int(h["id"]), h["name"], h.get("localized_name", h["name"]), now) for h in data],
                    )
        except Exception:
            pass

    def get_hero_id_and_name(self, hero_key: str) -> Tuple[Optional[int], str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, localized_name FROM heroes WHERE name = ?", (hero_key,)
            ).fetchone()
            if row:
                return int(row[0]), str(row[1])
        fallback_name = DEFAULT_BUILDS.get(hero_key, {}).get(
            "name", hero_key.replace("npc_dota_hero_", "").replace("_", " ").title()
        )
        return None, fallback_name

    def get_all_hero_names(self) -> List[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT localized_name FROM heroes ORDER BY localized_name").fetchall()
        if rows:
            return [r[0] for r in rows]
        return sorted([
            "Anti-Mage", "Axe", "Bloodseeker", "Bristleback", "Centaur Warrunner",
            "Crystal Maiden", "Dazzle", "Drow Ranger", "Ember Spirit", "Faceless Void",
            "Grimstroke", "Huskar", "Invoker", "Jakiro", "Juggernaut",
            "Legion Commander", "Lion", "Mars", "Nyx Assassin", "Phantom Assassin",
            "Queen of Pain", "Shadow Shaman", "Slark", "Sniper", "Storm Spirit",
            "Templar Assassin", "Tidehunter", "Timbersaw", "Treant Protector", "Ursa",
            "Witch Doctor",
        ])

    # --- Метаданные предметов (id -> slug, name) ---
    def ensure_items_meta(self, allow_network: bool = True) -> None:
        now = time.time()
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*), MIN(updated_at) FROM items_meta").fetchone()
            count, min_ts = row if row else (0, None)
            if count and min_ts and (now - min_ts < CACHE_TTL * 7):
                return
        if not allow_network:
            return
        try:
            data = self._fetch_json(f"{OPENDOTA_BASE}/constants/items", timeout=10.0)
            if isinstance(data, dict):
                rows = []
                for key_name, meta in data.items():
                    if not isinstance(meta, dict) or "id" not in meta:
                        continue
                    item_id = int(meta["id"])
                    dname = str(meta.get("dname") or key_name.replace("_", " ").title())
                    rows.append((item_id, str(key_name), dname, now))
                if rows:
                    with self._connect() as conn:
                        conn.executemany(
                            "INSERT OR REPLACE INTO items_meta (id, key_name, display_name, updated_at) VALUES (?, ?, ?, ?)",
                            rows,
                        )
        except Exception:
            pass

    def _get_item_meta_map(self) -> Dict[int, Tuple[str, str]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT id, key_name, display_name FROM items_meta").fetchall()
        return {int(r[0]): (str(r[1]), str(r[2])) for r in rows}

    # --- Контрпики ---
    def get_counters(self, hero_id: int, allow_network: bool = True) -> List[Tuple[str, float]]:
        now = time.time()
        raw_matchups = None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data_json, updated_at FROM matchups WHERE hero_id = ?", (hero_id,)
            ).fetchone()
            if row and (now - float(row[1]) < CACHE_TTL):
                try:
                    raw_matchups = json.loads(row[0])
                except json.JSONDecodeError:
                    raw_matchups = None

        if raw_matchups is None and allow_network:
            try:
                data = self._fetch_json(f"{OPENDOTA_BASE}/heroes/{hero_id}/matchups")
                if isinstance(data, list):
                    raw_matchups = data
                    with self._connect() as conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO matchups (hero_id, data_json, updated_at) VALUES (?, ?, ?)",
                            (hero_id, json.dumps(data), now),
                        )
            except Exception:
                if row:
                    try:
                        raw_matchups = json.loads(row[0])
                    except Exception:
                        raw_matchups = []

        if not raw_matchups:
            return []

        with self._connect() as conn:
            hero_names = {
                int(r[0]): str(r[1])
                for r in conn.execute("SELECT id, localized_name FROM heroes").fetchall()
            }

        scored: List[Tuple[str, float]] = []
        for m in raw_matchups:
            games = int(m.get("games_played", 0))
            if games < 15:
                continue
            wins = int(m.get("wins", 0))
            wr = (wins / games) * 100.0
            delta = round(wr - 50.0, 1)
            opp_name = hero_names.get(int(m.get("hero_id", 0)), f"Hero #{m.get('hero_id')}")
            scored.append((opp_name, delta))

        scored.sort(key=lambda x: x[1])
        return scored[:3]

    # --- Живые сборки itemPopularity по стадиям ---
    def get_item_popularity(self, hero_id: int, allow_network: bool = True) -> Dict[str, List[Tuple[str, str]]]:
        """Возвращает {'early': [(display, slug), ...], 'mid': [...], 'late': [...]}."""
        now = time.time()
        raw = None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data_json, updated_at FROM item_popularity WHERE hero_id = ?", (hero_id,)
            ).fetchone()
            if row and (now - float(row[1]) < CACHE_TTL):
                try:
                    raw = json.loads(row[0])
                except json.JSONDecodeError:
                    raw = None

        if raw is None and allow_network:
            try:
                data = self._fetch_json(f"{OPENDOTA_BASE}/heroes/{hero_id}/itemPopularity")
                if isinstance(data, dict):
                    raw = data
                    with self._connect() as conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO item_popularity (hero_id, data_json, updated_at) VALUES (?, ?, ?)",
                            (hero_id, json.dumps(data), now),
                        )
            except Exception:
                if row:
                    try:
                        raw = json.loads(row[0])
                    except Exception:
                        raw = None

        if not raw:
            return {}

        meta_map = self._get_item_meta_map()
        if not meta_map:
            return {}

        # Маппинг ключей OpenDota itemPopularity на наши 3 стадии
        stage_keys = {
            "early": "early_game_items",
            "mid": "mid_game_items",
            "late": "late_game_items",
        }
        result: Dict[str, List[Tuple[str, str]]] = {}
        for our_stage, api_key in stage_keys.items():
            bucket = raw.get(api_key) or {}
            if not isinstance(bucket, dict):
                continue
            sorted_ids = sorted(bucket.items(), key=lambda kv: int(kv[1]), reverse=True)
            items: List[Tuple[str, str]] = []
            for str_id, _count in sorted_ids:
                try:
                    iid = int(str_id)
                except ValueError:
                    continue
                if iid in meta_map:
                    key_name, dname = meta_map[iid]
                    # Пропускаем расходники и рецепты в мид/лейт
                    if "recipe" in key_name:
                        continue
                    items.append((dname, key_name))
                if len(items) >= 4:
                    break
            if items:
                result[our_stage] = items
        return result

    # --- Кэш иконок предметов с CDN Valve ---
    def get_item_icon_path(self, slug: str, allow_network: bool = True) -> Optional[str]:
        if not slug:
            return None
        safe_slug = "".join(c for c in slug.lower() if c.isalnum() or c == "_")
        if not safe_slug:
            return None
        local_path = os.path.join(self.icon_dir, f"{safe_slug}.png")
        if os.path.exists(local_path) and os.path.getsize(local_path) > 100:
            return local_path
        if not allow_network:
            return None
        try:
            url = CDN_ITEM_ICON.format(slug=safe_slug)
            req = urllib.request.Request(url, headers={"User-Agent": "Dota2PlusOverlay/2.0"})
            with self._opener.open(req, timeout=6.0) as resp:
                data = resp.read()
            if data and len(data) > 100:
                with open(local_path, "wb") as f:
                    f.write(data)
                return local_path
        except Exception:
            pass
        return None

    # --- Профиль героя (быстрый локальный вызов или с сетью из фона) ---
    def get_hero_profile(self, hero_key: str, allow_network: bool = False) -> Dict:
        if allow_network:
            self.ensure_heroes(allow_network=True)
            self.ensure_items_meta(allow_network=True)

        hero_id, loc_name = self.get_hero_id_and_name(hero_key)
        base = DEFAULT_BUILDS.get(hero_key, {})
        counters: List[Tuple[str, float]] = []
        popularity: Dict[str, List[Tuple[str, str]]] = {}

        if hero_id is not None:
            counters = self.get_counters(hero_id, allow_network=allow_network)
            popularity = self.get_item_popularity(hero_id, allow_network=allow_network)

        return {
            "hero_key": hero_key,
            "hero_id": hero_id,
            "name": base.get("name", loc_name),
            "items": base.get("items", ["Boots of Speed", "Magic Wand", "Black King Bar"]),
            "skills": base.get("skills", "Q > W > E > Q > Q > R"),
            "divine": base.get("divine", DEFAULT_DIVINE),
            "counters": counters,
            "popularity": popularity,
        }

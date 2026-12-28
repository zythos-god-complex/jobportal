"use strict";
// Reads US states and cities out of the free-text location strings on feed rows, for the feed's Location filter.
// Sources write places every possible way ("Austin, TX", "Austin, Texas, United States", "US - CA - Sunnyvale",
// "San Francisco or New York", "Remote - US", "NYC"), so this is best effort: a location it cannot place goes into
// the "state not given" bucket instead of being dropped. Nothing here decides whether a job is shown at all; that
// was decided on the server (US or unclear locations only).
// The same reading exists in Python for automatic sending (pipeline/feed_filter.py): change both together.
(function () {
  const STATES = {
    AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CA: "California", CO: "Colorado", CT: "Connecticut",
    DE: "Delaware", DC: "Washington, D.C.", FL: "Florida", GA: "Georgia", HI: "Hawaii", ID: "Idaho", IL: "Illinois",
    IN: "Indiana", IA: "Iowa", KS: "Kansas", KY: "Kentucky", LA: "Louisiana", ME: "Maine", MD: "Maryland",
    MA: "Massachusetts", MI: "Michigan", MN: "Minnesota", MS: "Mississippi", MO: "Missouri", MT: "Montana",
    NE: "Nebraska", NV: "Nevada", NH: "New Hampshire", NJ: "New Jersey", NM: "New Mexico", NY: "New York",
    NC: "North Carolina", ND: "North Dakota", OH: "Ohio", OK: "Oklahoma", OR: "Oregon", PA: "Pennsylvania",
    RI: "Rhode Island", SC: "South Carolina", SD: "South Dakota", TN: "Tennessee", TX: "Texas", UT: "Utah",
    VT: "Vermont", VA: "Virginia", WA: "Washington", WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming",
  };
  const NAME_TO_CODE = {};
  for (const code of Object.keys(STATES)) NAME_TO_CODE[STATES[code].toLowerCase()] = code;
  Object.assign(NAME_TO_CODE, { "district of columbia": "DC", "washington dc": "DC", "washington d c": "DC", dc: "DC", "d c": "DC" });

  // Cities that are often written without their state. Only names that point to one place in practice; ambiguous
  // ones (Cambridge, Portland, Arlington, Columbus, Springfield, Birmingham, Rochester) are left out on purpose.
  const CITY_STATE = {
    "san francisco": "CA", "south san francisco": "CA", "los angeles": "CA", "san diego": "CA", "san jose": "CA",
    "palo alto": "CA", "mountain view": "CA", sunnyvale: "CA", "menlo park": "CA", "redwood city": "CA",
    "santa clara": "CA", "san mateo": "CA", "santa monica": "CA", "culver city": "CA", "el segundo": "CA",
    irvine: "CA", oakland: "CA", berkeley: "CA", fremont: "CA", cupertino: "CA", sacramento: "CA", "long beach": "CA",
    "costa mesa": "CA", pleasanton: "CA", "foster city": "CA", burlingame: "CA", hawthorne: "CA", pasadena: "CA",
    "new york": "NY", "new york city": "NY", brooklyn: "NY", manhattan: "NY", buffalo: "NY",
    seattle: "WA", bellevue: "WA", redmond: "WA", kirkland: "WA", tacoma: "WA", spokane: "WA",
    austin: "TX", dallas: "TX", houston: "TX", "san antonio": "TX", plano: "TX", irving: "TX", frisco: "TX",
    "fort worth": "TX", "el paso": "TX", boston: "MA", somerville: "MA", waltham: "MA", chicago: "IL",
    denver: "CO", boulder: "CO", "colorado springs": "CO", atlanta: "GA", alpharetta: "GA", miami: "FL",
    tampa: "FL", orlando: "FL", jacksonville: "FL", "fort lauderdale": "FL", philadelphia: "PA", pittsburgh: "PA",
    phoenix: "AZ", scottsdale: "AZ", tempe: "AZ", chandler: "AZ", tucson: "AZ", "salt lake city": "UT", lehi: "UT",
    raleigh: "NC", durham: "NC", charlotte: "NC", nashville: "TN", memphis: "TN", minneapolis: "MN",
    "saint paul": "MN", "st paul": "MN", detroit: "MI", "ann arbor": "MI", cincinnati: "OH", cleveland: "OH",
    indianapolis: "IN", "kansas city": "MO", "st louis": "MO", "saint louis": "MO", "las vegas": "NV", reno: "NV",
    mclean: "VA", reston: "VA", herndon: "VA", chantilly: "VA", "tysons": "VA", "tysons corner": "VA",
    baltimore: "MD", bethesda: "MD", "fort meade": "MD", "annapolis junction": "MD", "jersey city": "NJ",
    newark: "NJ", hoboken: "NJ", princeton: "NJ", stamford: "CT", hartford: "CT", providence: "RI",
    honolulu: "HI", omaha: "NE", madison: "WI", milwaukee: "WI", "new orleans": "LA", "oklahoma city": "OK",
    tulsa: "OK", albuquerque: "NM", boise: "ID", huntsville: "AL", louisville: "KY", anchorage: "AK",
    wilmington: "DE", "sioux falls": "SD", fargo: "ND", "des moines": "IA", "little rock": "AR", bentonville: "AR",
  };
  // Other ways of writing a city: alias -> the name used above.
  const CITY_ALIAS = {
    nyc: "new york", "new york city": "new york", "ny metro": "new york", sf: "san francisco",
    "san francisco bay": "san francisco", "sf bay": "san francisco", "bay": "san francisco",
    "silicon valley": "san jose", philly: "philadelphia",
    "st louis": "saint louis", "st paul": "saint paul", "salt lake": "salt lake city", "slc": "salt lake city",
    vegas: "las vegas",
  };

  const US_WORDS = new Set(["united states", "united states of america", "usa", "us", "u s", "u s a", "america", "nationwide"]);
  // Words that say how, not where; dropped before a place is read.
  const NOISE = /\b(remote|hybrid|onsite|on site|in office|office|hq|headquarters|metro|metropolitan|area|greater|region|based|anywhere|flexible|virtual|wfh|work from home|eligible|only|first|friendly|preferred|or)\b/g;
  const FOREIGN = new Set([
    "canada", "india", "united kingdom", "uk", "england", "scotland", "germany", "france", "ireland", "israel", "mexico",
    "brazil", "australia", "singapore", "japan", "china", "spain", "netherlands", "poland", "colombia", "argentina",
    "philippines", "switzerland", "sweden", "italy", "portugal", "korea", "south korea", "taiwan", "vietnam",
    "indonesia", "uae", "united arab emirates", "romania", "ukraine", "turkey", "egypt", "nigeria", "south africa",
    "kenya", "new zealand", "belgium", "denmark", "norway", "finland", "austria", "czech republic", "czechia",
    "hungary", "greece", "chile", "peru", "costa rica", "malaysia", "thailand", "pakistan", "bangladesh",
    "saudi arabia", "qatar", "luxembourg", "serbia", "bulgaria", "croatia", "estonia", "latvia", "lithuania",
    "hong kong", "emea", "apac", "latam", "europe", "asia",
    // provinces, and cities whose country or state code collides with a US state code (IN, CA, DE, IL, CO, ...)
    "ontario", "quebec", "british columbia", "alberta", "on", "bc", "qc", "ab",
    "toronto", "vancouver", "montreal", "ottawa", "calgary", "waterloo", "bangalore", "bengaluru", "hyderabad",
    "pune", "mumbai", "chennai", "gurgaon", "gurugram", "noida", "delhi", "new delhi", "berlin", "munich",
    "hamburg", "frankfurt", "tel aviv", "london", "dublin", "paris", "amsterdam", "sydney", "melbourne", "tokyo",
    "bogota", "medellin", "sao paulo", "mexico city", "guadalajara", "buenos aires", "warsaw", "krakow", "lisbon",
    "madrid", "barcelona", "zurich", "stockholm",
  ]);
  const SPLIT_ALTERNATIVES = /\s*(?:;|\||•|\/|\s+or\s+|\s+and\s+|\s&\s)\s*/i;
  const NONE = "s:--";

  const labels = new Map([[NONE, "US, state not given"]]);
  for (const code of Object.keys(STATES)) labels.set("s:" + code, STATES[code]);

  function fold(text) {
    return String(text).normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  }

  function titleCase(text) {
    return text.replace(/\b[a-z]/g, (ch) => ch.toUpperCase());
  }

  function cityKey(state, name, written) {
    const key = "c:" + state + ":" + name;
    // the name as the source wrote it when it is the same words ("McLean"), else our own capitals
    if (!labels.has(key)) labels.set(key, (written && fold(written) === name ? written.trim() : titleCase(name)) + ", " + state);
    return key;
  }

  /** One alternative ("Austin, Texas, United States") -> {state, city} | {state: null} | null when it is abroad. */
  function readPlace(part) {
    const raw = part.replace(/\([^)]*\)/g, " ")
      .replace(/\b(USA?)-([A-Z]{2})-/g, "$1, $2, ")          // "USA-CA-San Francisco"
      .split(/,|\s[-–—]\s|:/).map((t) => t.trim()).filter(Boolean);
    const pieces = [];
    for (const piece of raw) {
      const m = /^(.*\S)\s+([A-Z]{2})$/.exec(piece);      // "Austin TX" written without a comma
      if (m && STATES[m[2]]) pieces.push(m[1], m[2]); else pieces.push(piece);
    }
    const tokens = [];
    for (const original of pieces) {
      const folded = fold(original);
      if (!folded) continue;
      // a state code exactly as written ("OR", "IN") is read before anything else, so it is never taken for a word
      if (/^[A-Z]{2}$/.test(original) && STATES[original]) { tokens.push({ text: folded, code: original, written: original }); continue; }
      if (FOREIGN.has(folded)) return null;
      if (US_WORDS.has(folded)) continue;
      const cleaned = folded.replace(NOISE, " ").replace(/\s+/g, " ").trim();
      if (!cleaned) continue;
      if (FOREIGN.has(cleaned)) return null;
      if (US_WORDS.has(cleaned)) continue;
      tokens.push({ text: cleaned, code: "", written: original });
    }
    if (!tokens.length) return { state: null };

    // 1. an explicit state: a two-letter code as written, else a state name. Read from the end ("City, ST").
    let stateAt = -1; let state = null;
    for (let i = tokens.length - 1; i >= 0 && !state; i--) {
      const t = tokens[i];
      if (t.code) { state = t.code; stateAt = i; }
      else if (NAME_TO_CODE[t.text] && !(tokens.length === 1 && CITY_STATE[t.text])) { state = NAME_TO_CODE[t.text]; stateAt = i; }
    }
    if (state) {
      // the city sits next to the state: before it ("Austin, TX") or after it ("US - CA - Sunnyvale")
      const near = stateAt > 0 ? tokens[stateAt - 1] : tokens[stateAt + 1];
      let city = near && !near.code && !NAME_TO_CODE[near.text] && /[a-z]/.test(near.text) && near.text.length <= 40 ? near.text : "";
      if (near && near.text === "new york" && state === "NY") city = "new york";
      if (near && near.text === "washington" && state === "DC") city = "washington";
      city = CITY_ALIAS[city] || city;
      return { state, city, written: near ? near.written : "" };
    }
    // 2. a well-known city written without its state
    for (const t of tokens) {
      const name = CITY_ALIAS[t.text] || t.text;
      if (CITY_STATE[name]) return { state: CITY_STATE[name], city: name, written: t.written };
    }
    return { state: null };
  }

  /** Place keys of one location string. `country` is the source's own ISO code for it, when it gave one. */
  function keysOfLocation(text, country) {
    const out = [];
    if (country && String(country).toUpperCase() !== "US") return out;
    const cleaned = String(text || "").replace(/[–—]/g, "-");
    for (const part of cleaned.split(SPLIT_ALTERNATIVES)) {
      if (!part.trim()) continue;
      const place = readPlace(part);
      if (!place) continue;
      if (!place.state) { out.push(NONE); continue; }
      out.push("s:" + place.state);
      if (place.city) out.push(cityKey(place.state, place.city, place.written));
    }
    return out;
  }

  /** Every place a feed row is in (its own locations and those of the postings grouped under it), as keys:
   *  "s:CA" for a state, "c:CA:san francisco" for a city, "s:--" when a US location names no state (US-wide,
   *  remote, or not given). Cached on the row. */
  function placesOf(row) {
    if (row._places) return row._places;
    const keys = new Set();
    const locs = Array.isArray(row.locations) ? row.locations : [];
    const countries = Array.isArray(row.countries) && row.countries.length === locs.length ? row.countries : [];
    locs.forEach((loc, i) => { for (const k of keysOfLocation(loc, countries[i])) keys.add(k); });
    for (const m of Array.isArray(row.members) ? row.members : []) {
      for (const loc of Array.isArray(m && m[2]) ? m[2] : []) for (const k of keysOfLocation(loc, "")) keys.add(k);
    }
    if (!keys.size) keys.add(NONE);
    row._places = [...keys];
    return row._places;
  }

  window.JobsPlaces = {
    NONE,
    placesOf,
    keysOfLocation,
    isState: (key) => key.startsWith("s:"),
    stateCode: (key) => (key === NONE ? "" : key.split(":")[1] || ""),
    /** Display name of a key. A city no row has named yet (a saved filter) is spelled from the key itself. */
    label(key) {
      if (labels.has(key)) return labels.get(key);
      const parts = String(key).split(":");
      return parts[0] === "c" && parts.length >= 3 ? titleCase(parts.slice(2).join(":")) + ", " + parts[1] : String(key);
    },
  };
})();

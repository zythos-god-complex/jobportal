"""Bundled geography tables for locations.py. All names are lower case, accents and periods removed."""
from __future__ import annotations


def _set(text: str) -> frozenset[str]:
    return frozenset(w.strip() for w in text.replace("\n", ",").split(",") if w.strip())


US_STATES = _set("""alabama, alaska, arizona, arkansas, california, colorado, connecticut, delaware, florida,
hawaii, idaho, illinois, indiana, iowa, kansas, kentucky, louisiana, maine, maryland, massachusetts, michigan,
minnesota, mississippi, missouri, montana, nebraska, nevada, new hampshire, new jersey, new mexico, new york,
north carolina, north dakota, ohio, oklahoma, oregon, pennsylvania, rhode island, south carolina, south dakota,
tennessee, texas, utah, vermont, virginia, washington, west virginia, wisconsin, wyoming,
district of columbia, washington dc, puerto rico, guam""")

US_STATE_ABBR = _set("""AL, AK, AZ, AR, CA, CO, CT, DE, FL, GA, HI, ID, IL, IN, IA, KS, KY, LA, ME, MD, MA, MI, MN, MS, MO,
MT, NE, NV, NH, NJ, NM, NY, NC, ND, OH, OK, OR, PA, RI, SC, SD, TN, TX, UT, VT, VA, WA, WV, WI, WY, DC, PR, GU""")

# Strings that mean the United States itself.
US_COUNTRY = _set("united states, united states of america, usa, us, usca")

# Informal city abbreviations, exact-token matches only.
US_CITY_ALIASES = _set("sf, ssf, nyc, ny, sea, chi, atl, la, dc, bos, sj, sd, pdx, atx, dfw")
NON_US_CITY_ALIASES = _set("tor, cdmx, ldn, yvr, blr")

US_CITIES = _set("""new york, new york city, brooklyn, manhattan, san francisco, south san francisco, bay area, san francisco bay,
los angeles, seattle, bellevue, redmond, kirkland, tacoma, spokane, austin, houston, dallas, plano, irving, san antonio,
fort worth, el paso, boston, chicago, denver, boulder, colorado springs, atlanta, miami, orlando, tampa, jacksonville,
fort lauderdale, washington, mclean, arlington, reston, herndon, tysons, tysons corner, bethesda, rockville,
baltimore, laurel, annapolis, norfolk, virginia beach, philadelphia, pittsburgh, newark, jersey city,
hoboken, princeton, stamford, hartford, new haven, providence, portland, salt lake city, lehi, provo, phoenix, scottsdale,
tempe, tucson, las vegas, reno, san diego, san jose, santa clara, sunnyvale, mountain view, palo alto, menlo park,
redwood city, san mateo, foster city, burlingame, cupertino, fremont, oakland, berkeley, emeryville, santa monica,
culver city, el segundo, irvine, santa barbara, sacramento, minneapolis, st paul, saint paul, detroit, ann arbor,
grand rapids, cleveland, columbus, cincinnati, indianapolis, milwaukee, madison, kansas city, st louis, saint louis,
omaha, des moines, nashville, memphis, charlotte, raleigh, durham, research triangle park, charleston, greenville,
new orleans, baton rouge, oklahoma city, tulsa, louisville, lexington, honolulu, anchorage, boise, albuquerque,
san juan, somerville, waltham, burlington, springfield, fayetteville, kitsap, wilmington, dayton,
huntsville, buffalo, albany, syracuse, long island city, west coast, east coast,
northeast, southeast, southwest, midwest, pacific northwest""")

NON_US_CITIES = _set("""london, edinburgh, glasgow, belfast, cardiff, bristol, leeds, liverpool, dublin, cork, galway,
paris, lyon, marseille, toulouse, nice, berlin, munich, hamburg, frankfurt, cologne, dusseldorf, stuttgart, leipzig,
amsterdam, rotterdam, the hague, utrecht, eindhoven, brussels, antwerp, ghent, luxembourg, zurich, geneva, basel, lausanne,
vienna, prague, brno, warsaw, krakow, wroclaw, gdansk, poznan, budapest, bucharest, cluj, sofia, athens, thessaloniki,
istanbul, ankara, madrid, barcelona, valencia, seville, lisbon, porto, rome, milan, turin, stockholm,
gothenburg, malmo, oslo, bergen, copenhagen, aarhus, helsinki, tampere, tallinn, riga, vilnius, kyiv, kiev, lviv, minsk,
moscow, saint petersburg, belgrade, zagreb, ljubljana, bratislava, sarajevo, skopje, tirana, reykjavik, tel aviv,
jerusalem, haifa, herzliya, ramat gan, petah tikva, beer sheva, dubai, abu dhabi, riyadh, jeddah, doha, kuwait city,
manama, amman, beirut, cairo, lagos, abuja, accra, nairobi, kigali, kampala, addis ababa, casablanca, tunis, algiers,
cape town, johannesburg, pretoria, durban, bengaluru, bangalore, hyderabad, mumbai, delhi, new delhi, gurgaon, gurugram,
noida, pune, chennai, kolkata, ahmedabad, jaipur, kochi, chandigarh, singapore, hong kong, kowloon, tokyo, osaka, kyoto,
yokohama, nagoya, fukuoka, seoul, busan, taipei, taichung, kaohsiung, shanghai, beijing, shenzhen, guangzhou, hangzhou,
chengdu, macau, sydney, melbourne, brisbane, perth, adelaide, canberra, gold coast, auckland, wellington, christchurch,
toronto, vancouver, montreal, ottawa, calgary, edmonton, winnipeg, quebec city, mississauga, kitchener, halifax, mexico city, guadalajara, monterrey, queretaro, tijuana, heredia, bogota, medellin, cali, quito, lima, santiago, valparaiso, buenos aires, montevideo, asuncion, caracas,
sao paulo, rio de janeiro, brasilia, belo horizonte, curitiba, porto alegre, manila, cebu, jakarta, bali, kuala lumpur,
penang, bangkok, chiang mai, ho chi minh city, saigon, hanoi, da nang, phnom penh, yangon, lahore, karachi, islamabad,
dhaka, colombo, kathmandu, almaty, tashkent, tbilisi, batumi, kutaisi, yerevan, baku""")

# City names shared by a major US and non-US place. Alone they settle nothing; with a state or country they follow it.
AMBIGUOUS_CITIES = _set("""cambridge, birmingham, manchester, oxford, reading, hamilton, victoria, richmond, columbia, naples,
alexandria, cordoba, panama city, waterloo""")

# US places named like a bigger foreign city, where the two letters after them are the state even if they are also a country code.
US_NAMESAKES = frozenset({("dublin", "CA"), ("london", "KY"), ("paris", "TN"), ("paris", "KY")})

# Cities whose "WA" is Western Australia, not Washington.
AU_WA_CITIES = _set("perth, fremantle, joondalup")

COUNTRIES = _set("""afghanistan, albania, algeria, andorra, angola, argentina, armenia, australia, austria, azerbaijan, bahamas,
bahrain, bangladesh, barbados, belarus, belgium, belize, benin, bhutan, bolivia, bosnia and herzegovina, botswana,
brazil, brunei, bulgaria, cambodia, cameroon, canada, chile, china, colombia, costa rica, croatia, cuba, cyprus, czechia,
czech republic, denmark, dominican republic, ecuador, egypt, el salvador, estonia, ethiopia, fiji, finland, france,
germany, ghana, greece, guatemala, honduras, hong kong, hungary, iceland, india, indonesia, iran, iraq, ireland,
israel, italy, ivory coast, jamaica, japan, kazakhstan, kenya, korea, south korea, republic of korea, kosovo, kuwait,
kyrgyzstan, laos, latvia, liechtenstein, lithuania, luxembourg, macao, malaysia, maldives, malta,
mauritius, mexico, moldova, monaco, mongolia, montenegro, morocco, mozambique, myanmar, namibia, nepal, netherlands,
the netherlands, holland, new zealand, nicaragua, nigeria, north macedonia, norway, oman, pakistan, palestine, panama,
paraguay, peru, philippines, poland, portugal, qatar, romania, russia, rwanda, saudi arabia, senegal, serbia,
singapore, slovakia, slovenia, south africa, spain, sri lanka, sweden, switzerland, taiwan, tanzania, thailand,
trinidad and tobago, tunisia, turkiye, uganda, ukraine, united arab emirates, uae, united kingdom, uk, great britain,
england, scotland, wales, northern ireland, uruguay, uzbekistan, venezuela, vietnam, viet nam, zambia, zimbabwe""")

# Codes and regions that appear as exact tokens only.
NON_US_CODES = frozenset("""AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV
BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM
FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO
JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS
MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PS PT PW PY QA RE RO RS RU RW
SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG
UM UY UZ VC VE VG VN VU WF WS YE YT ZA ZM ZW UK""".split())
ALPHA3 = _set("gbr, deu, fra, irl, can, aus, ind, swe, nld, esp, ita, jpn, sgp, bra, mex, pol, isr, che, kor, chn, ire")
REGIONS_NON_US = _set("""emea, apac, latam, europe, european union, eu, asia, asia pacific, middle east, africa, oceania,
latin america, south america, central america, caribbean, dach, nordics, anz""")

# Canadian provinces and other well-known foreign subdivisions (full names; they decide the country).
FOREIGN_REGIONS = _set("""ontario, quebec, british columbia, alberta, manitoba, saskatchewan, nova scotia, new brunswick,
newfoundland and labrador, prince edward island, yukon, northwest territories, nunavut,
new south wales, queensland, western australia, south australia, tasmania,
australian capital territory, northern territory, baden wurttemberg, bavaria, bayern, hesse, hessen, north rhine westphalia,
saxony, lower saxony, karnataka, maharashtra, telangana, tamil nadu, haryana, uttar pradesh, kerala, gujarat,
catalonia, andalusia, ile de france, lombardy, noord holland, zuid holland, skane, stockholm county""")
FOREIGN_REGION_ABBR = _set("AB, BC, MB, NB, NS, ON, QC, SK, NT, NU, YT, NSW, VIC, QLD, TAS, ACT")

# Neither country nor place: words that only say how or where the work is done.
REMOTE_WORDS = ("remote", "distributed", "anywhere", "virtual", "wfh", "work from home", "telecommute", "telecommuting")
NEUTRAL_WORDS = ("hybrid", "onsite", "on site", "in office", "office", "hq", "headquarters", "flexible",
                 "metro", "metropolitan", "area", "greater", "based", "within", "from", "in", "the", "of", "or")

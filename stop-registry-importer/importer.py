#!/usr/bin/env python3

"""
Stop Registry Importer — Jore3 → Jore4

Imports stop place data from a Jore3 MSSQL database into the Jore4 stop registry via Tiamat GraphQL API through Hasura
GraphQL API.

Configuration:
    Reads environment variables (or .env file) for the GraphQL endpoint, Hasura admin secret, and Jore3 DB credentials.

Data Retrieval:
    - get_jore3_stops()       — Queries the Jore3 MSSQL database, joining stop, node, stop area, equipment, and
                                accessibility tables. Returns stops grouped by stop area ID.
    - get_jore3_stop_areas()  — Queries Jore3 for stop areas that belong to networks 1 and 3 and have more than one stop
                                (i.e. multi-quay areas). Yields rows as a generator.
    - get_jore4_stop_points() — Fetches existing scheduled stop points from Jore4 via GraphQL. Returns them as a dict
                                keyed by label.

Data Mapping:
    - quayInputForJore4Stop() — Transforms a single Jore3 stop row into the Jore4 GraphQL QuayInput format, mapping
      fields like shelter type, electricity, condition, accessibility properties, and equipment using helper functions
      (mapStopModel, mapStopType, mapStopElectricity, mapStopCondition, mapBoolean, toFloat).

Import Loop (main logic):
    For each Jore3 stop area:
      1. Iterates over all stops in that area.
      2. Matches each stop to an existing Jore4 stop point by label (letter + number).
      3. Builds a list of quay inputs and collects coordinates / validity periods.
      4. update_stop_place() — Sends a GraphQL mutation to create/update the stop place with averaged quay coordinates,
         merged validity periods, and all quays attached.
      5. update_stop_point() — For each quay returned by the mutation, links the Jore4 scheduled stop point back to the
         new NeTEx ID via another GraphQL mutation.

Summary:
    Jore3 MSSQL → Python mapping → Jore4 Hasura GraphQL: migrates stop places (with quays, accessibility, equipment,
    and shelter data) from the legacy system into the new one, and cross-references the created stop places back to the
    existing scheduled stop points.

Jore3 Source Tables (MSSQL):
    The main query (get_jore3_stops) joins five tables:

        jr_pysakki (p)               — Stop properties (name, shelter, postal code, etc.)
        jr_solmu (s)                 — Node coordinates and label parts (solkirjain, sollistunnus)
        jr_lij_pysakkialue (pa)      — Stop area grouping (pysalueid)
        jr_varustelutiedot_uusi (vt) — Equipment details (shelter type, electricity, signs)
        jr_esteettomyys (e)          — Accessibility properties (slopes, curb distances) [LEFT JOIN]

    The stop area query (get_jore3_stop_areas) selects areas from networks 1 & 3 with > 1 stop.

Jore4 Target (Hasura GraphQL — stop_registry.mutateStopPlace):

    Stop Place level mapping:
        Jore3 column         → GraphQL field                  Notes
        ─────────────────────────────────────────────────────────────────────
        pysalueid            → privateCode.value              Stop area ID (type: HSL/JORE-3)
        pysnimi              → name (lang: fin)               Stop name Finnish
        pysnimipitka         → alternativeNames[fin, alias]   Long name Finnish
        pysnimipitkar        → alternativeNames[swe, alias]   Long name Swedish
        pysnimir             → alternativeNames[swe, transl.] Stop name Swedish
        avg(quay coords)     → geometry.coordinates           Centroid of all quays
        min(validity_start)  → keyValues["validityStart"]     Earliest stop point start
        max(validity_end)    → keyValues["validityEnd"]       Latest stop point end
        verkko (via pa)      → transportMode                  mapTransportMode: 1→bus, 3→tram

    Quay level mapping (one quay per stop in the area):
        Jore3 column         → GraphQL field                  Notes
        ─────────────────────────────────────────────────────────────────────
        solkirjain +
          sollistunnus       → publicCode                     Stop label (e.g. "H1234")
        soltunnus            → privateCode.value              Node ID (type: HSL/JORE-3)
        pyspaikannimi        → description (lang: fin)        Place description Finnish
        pyspaikannimir       → alternativeNames[swe]          Place description Swedish
        postinro             → keyValues["postalCode"]        Postal code
        pyssade              → keyValues["functionalArea"]    Functional area radius
        pysosoite            → keyValues["streetAddress"]     Street address
        (from Jore4 SP)      → geometry.coordinates           Coordinates from stop point
        (from Jore4 SP)      → keyValues["validityStart"]     From existing scheduled stop point
        (from Jore4 SP)      → keyValues["validityEnd"]       From existing scheduled stop point
        (hardcoded)          → keyValues["stopState"]         Always "InOperation"
        (hardcoded)          → keyValues["virtual"]           Always "false"
        (hardcoded)          → keyValues["priority"]          Always "10"
        pyslaituri           → generalSign[0].content.value   Content of platform sign
        pyslaituri           → generalSign[0].signContentType "TransportModePoint" if not NULL

    Generic equipment infomration (from jr_varustelutiedot_uusi):
        Jore3 column         → GraphQL field                  Notes
        ─────────────────────────────────────────────────────────────────────
        runkolinjavarustus   → keyValues["mainLine"]          "true" if not NULL
        selite               → generalSign[0].note (lang:fin) value of the selite field

    Accessibility assessment (per quay, from jr_esteettomyys):
        Jore3 column         → GraphQL field                   Conversion
        ─────────────────────────────────────────────────────────────────────
        korotus_ajorataan    → curbBackOfRailDistance          toFloat
        alapiena_korkeus     → lowerCleatHeight                toFloat
        varoitusalue         → platformEdgeWarningArea         mapBoolean (1→True, else→False)
        pituuskaltevuus      → stopAreaLengthwiseSlope         toFloat
        sivukaltevuus        → stopAreaSideSlope               toFloat
        esteeton_kulku       → stopAreaSurroundingsAccessible  mapBoolean
        korotus_kaytavaan    → stopElevationFromSidewalk       toFloat
        pysakin_malli        → stopType                        mapStopModel (see below)
        luokka               → wheelchairAccess                True if luokka == 1, else False
        luokka               → stepFreeAccess                  True if luokka == 1, else False

    Limitations (all hardcoded to FALSE):
        visualSignsAvailable, audibleSignalsAvailable, escalatorFreeAccess, liftFreeAccess,

    Shelter equipment (per quay, from jr_esteettomyys):
        Jore3 column         → GraphQL field                   Conversion
        ─────────────────────────────────────────────────────────────────────
        penkki               → outsideBench                    mapBoolean
        valaistus            → shelterLighting                 mapBoolean

    Shelter equipment (per quay, from jr_varustelutiedot_uusi):
        Jore3 column         → GraphQL field                   Conversion
        ─────────────────────────────────────────────────────────────────────
        pysakkityyppi        → shelterType                     mapStopType (see below)
        pysakkityyppi        → enclosed                        True if "01" or "02"
        sahko                → shelterElectricity              mapStopElectricity (see below)
        katos_kunto          → shelterCondition                mapStopCondition (see below)
        kpl_pysakkityyppi    → (shelter list multiplier)       Number of shelter copies
        lisavarusteet +
          kpl_lisavarusteet  → timetableCabinets               Count if lisavarusteet == "01", else 0
        roska_astia          → trashCan                        mapBoolean
        nayttolaitteet       → shelterHasDisplay               mapBoolean
        lisavarusteet        → bicycleParking                  True if "03" or "04"
        kpl_kilvet           → generalSign.numberOfFrames      toFloat
        (hardcoded)          → leaningRail                     Always False
        (hardcoded)          → shelterFasciaBoardTaping        Always False
        jdc_nro | cc_nro     → shelterExternalId               Only for the first shelter of the stop

Value Mappings:

    mapTransportMode (verkko → transportMode):
        1 → "bus"    2 → "metro"    3 → "tram"    4 → "rail"    5 → "water"    else → "unknown"

    mapStopModel (pysakin_malli → stopType):
        "1" → "pullOut"    "2" → "busBulb"    "4" → "inLane"    else → "other"

    mapStopType (pysakkityyppi → shelterType):
        "01" → "glass"   "02" → "steel"   "04" → "post"      "05" → "urban"
        "06" → "concrete" "07" → "wooden"  else → "virtual"

    mapStopElectricity (sahko → shelterElectricity):
        "01" → "none"     "02" → "continuous"    else → "light"

    mapStopCondition (katos_kunto → shelterCondition):
        "01" → "good"     "02" → "mediocre"      else → "bad"

Post-import Linking:
    After creating each stop place, the returned quay NeTEx IDs are written back to the Jore4 scheduled stop points via:

        UPDATE service_pattern_scheduled_stop_point
        SET stop_place_ref = <quay NeTEx ID>
        WHERE label = <quay publicCode>
"""

import time
import os
import pymssql
import requests
import simplejson as json
import environ
import logging

logging.basicConfig(
    format="%(asctime)s.%(msecs)03d %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

env = environ.Env(
    HASURA_API_URL=(str,'http://localhost:3201/v1/graphql'),
    HASURA_ADMIN_SECRET=(str,'hasura'),
    SOURCE_DB_USERNAME=(str,'sa'),
    SOURCE_DB_PASSWORD=(str,'P@ssw0rd'),
    SOURCE_DB_HOSTNAME=(str,'localhost'),
    SOURCE_DB_PORT=(str,'1433'),
    SOURCE_DB_DATABASE=(str,'jore3testdb'),
    SOURCE_DB_ENCRYPTION=(str,'off')
)

useDotenv = os.getenv("STOP_REGISTRY_IMPORTER_USE_DOTENV", "1").lower() not in ("0", "false", "no")
if useDotenv:
    environ.Env.read_env('.env')

debugResultCounts = os.getenv("STOP_REGISTRY_IMPORTER_DEBUG_RESULT_COUNTS", "").strip().lower()


def should_log_result_counts(kind):
    if debugResultCounts in ("1", "true", "yes", "all", "both"):
        return True
    enabled_kinds = {value.strip() for value in debugResultCounts.split(",") if value.strip()}
    return kind in enabled_kinds

graphql = env('HASURA_API_URL')
secret = env('HASURA_ADMIN_SECRET')

jore3Username = env('SOURCE_DB_USERNAME')
jore3Password = env('SOURCE_DB_PASSWORD')
jore3DatabaseHost = env('SOURCE_DB_HOSTNAME')
jore3DatabasePort = env('SOURCE_DB_PORT')
jore3DatabaseUrl = f"{jore3DatabaseHost}:{jore3DatabasePort}"
jore3DatabaseName = env('SOURCE_DB_DATABASE')
jore3DatabaseEncryption = env('SOURCE_DB_ENCRYPTION').strip().lower()

if jore3DatabaseEncryption not in ('off', 'request', 'require'):
    raise ValueError("SOURCE_DB_ENCRYPTION must be one of: off, request, require")

required_organisations = [
    "Helsinki",
    "Espoo",
    "HKL",
    "Vantaa",
    "Mediaterra",
    "JDC",
    "CC",
    "Finavia",
    "Sipoo",
    "Kirkkonummi",
    "Kauniainen",
    "Kerava",
    "HSL",
    "VR",
    "ELY",
    "Tuusula",
    "Nurmijärvi",
    "Siuntio",
    "PVP",
    "BeStones",
    "Prodecor",
    "Järvenpää",
    "Liikennevirasto",
    "HKR"
]

logging.info(f"Jore3 db: {jore3DatabaseUrl}/{jore3DatabaseName} as {jore3Username}; hasura at {graphql}")


def connect_to_jore3():
    return pymssql.connect(
        server=jore3DatabaseUrl,
        user=jore3Username,
        password=jore3Password,
        database=jore3DatabaseName,
        encryption=jore3DatabaseEncryption,
    )

def get_jore3_stops():

    stopPlaces = []
    with connect_to_jore3() as conn:

        with conn.cursor(as_dict=True) as cursor:

            cursor.execute(f"""SELECT * FROM jr_pysakki p
            INNER JOIN jr_solmu s ON (p.soltunnus = s.soltunnus)
            INNER JOIN jr_lij_pysakkialue pa ON (p.pysalueid = pa.pysalueid)
            INNER JOIN jr_varustelutiedot_uusi vt ON (p.soltunnus = vt.tunnus)
            LEFT JOIN jr_esteettomyys e ON (p.soltunnus = e.tunnus)
            ORDER BY p.pysviimpvm ASC;""")

            stopPlaces = cursor.fetchall()

    logging.info(f"Found {len(stopPlaces)} jore3 stop places")

    stopPlacesByArea = {}

    for x in stopPlaces:
        stopPlacesByArea.setdefault(x['pysalueid'], []).append(x)

    return stopPlacesByArea

def get_jore3_stop_areas():
    with connect_to_jore3() as conn:

        with conn.cursor(as_dict=True) as cursor:

            cursor.execute("""SELECT pa.nimi, pa.pysalueid, pa.verkko, s.sollistunnus, s.solkirjain FROM jr_pysakki p
            INNER JOIN jr_solmu s ON (s.soltunnus = p.soltunnus)
            INNER JOIN jr_lij_pysakkialue pa ON (p.pysalueid = pa.pysalueid)
            WHERE p.pysalueid IN (
            SELECT jp.pysalueid FROM jr_pysakki jp
            INNER JOIN jr_lij_pysakkialue jlp ON (jp.pysalueid = jlp.pysalueid)
            WHERE jlp.verkko IN (1, 3)
            GROUP BY jp.pysalueid
            HAVING COUNT(*) >= 1);
            """)

            for row in cursor:
                yield row

def get_jore4_stop_points():
    query = """query {
        service_pattern_scheduled_stop_point {
            label
            measured_location
            priority
            validity_start
            validity_end
        }
    }
    """
    headers = {'content-type': 'application/json; charset=UTF-8',
             'x-hasura-admin-secret': secret}
    response = requests.post(graphql, headers=headers, json={"query": query})
    json_data = response.json()
    if not json_data['data']:
        return {}

    stop_points = json.loads(response.content)['data']['service_pattern_scheduled_stop_point']
    result_dict = {}

    for x in stop_points:
        result_dict.setdefault(x['label'], []).append({
            'label': x['label'],
            'lat': x['measured_location']['coordinates'][1],
            'lon': x['measured_location']['coordinates'][0],
            'priority': str(x['priority']),
            'validity_start': x['validity_start'],
            'validity_end': x['validity_end']
        })

    return result_dict

def update_stop_point(label, netexid):
    mutation = """mutation UpdateStopRef(
      $netexid: String,
      $label: String) {
        update_service_pattern_scheduled_stop_point(where: {label: {_eq: $label}}, _set: {stop_place_ref: $netexid}) {
      affected_rows
      }
    }
    """
    variables = {
      "label": label,
      "netexid": netexid
    }
    headers = {'content-type': 'application/json; charset=UTF-8',
             'x-hasura-admin-secret': secret}
    response = requests.post(graphql, headers=headers, json={"query": mutation, "variables": variables})
    formatted = response.json()

    data = formatted.get("data") if isinstance(formatted, dict) else None
    if data:
        affected_rows = data.get("update_service_pattern_scheduled_stop_point", {}).get("affected_rows", 0)
        if affected_rows > 0:
            logging.info(f"Scheduled stop point {label} reference updated")
            return True
        logging.info(f"Scheduled stop point {label} reference update had no matching rows")
        return False
    else:
        errors = formatted.get("errors") if isinstance(formatted, dict) else None
        messages = [
            str(error.get("message"))
            for error in errors or []
            if isinstance(error, dict) and error.get("message")
        ]
        if messages:
            logging.error(f"Scheduled stop point {label} reference update failed: {'; '.join(messages)}")
        else:
            logging.error(f"Scheduled stop point {label} reference update failed:", formatted)
        return False

def get_jore4_organisations():
    query = """query {
      stop_registry {
        organisation {
          id
          name
        }
      }
    }
    """
    headers = {'content-type': 'application/json; charset=UTF-8',
             'x-hasura-admin-secret': secret}
    response = requests.post(graphql, headers=headers, json={"query": query})
    json_data = response.json()
    if not 'data' in json_data or not json_data['data']:
        return {}

    organisations = json_data['data']['stop_registry']['organisation']
    result_dict = {}

    for x in organisations:
        result_dict[x['name']] = x['id']

    return result_dict


def first_mutation_result(result):
    if isinstance(result, dict):
        return result
    if isinstance(result, list):
        return next((item for item in result if isinstance(item, dict)), None)
    return None


def insert_missing_organisations(jore4_organisations):
    for x in required_organisations:
        if x not in jore4_organisations:
            mutation = """mutation InsertOrganisation($name: String!) {
              stop_registry {
                mutateOrganisation(Organisation: {name: $name}) {
                  id
                  name
                }
              }
            }
            """
            variables = {
              "name": x
            }
            headers = {'content-type': 'application/json; charset=UTF-8',
                     'x-hasura-admin-secret': secret}
            response = requests.post(graphql, headers=headers, json={"query": mutation, "variables": variables})
            formatted = response.json()
            data = formatted.get("data") if isinstance(formatted, dict) else None

            if data:
                organisation = first_mutation_result(
                    data.get('stop_registry', {}).get('mutateOrganisation')
                )
                if organisation and organisation.get('id'):
                    logging.info(f"Organisation {x} inserted")
                    jore4_organisations[x] = organisation['id']
                else:
                    logging.error(f"Organisation {x} insertion returned no organisation id: {formatted}")
            else:
                errors = formatted.get("errors") if isinstance(formatted, dict) else None
                messages = [
                    str(error.get("message"))
                    for error in errors or []
                    if isinstance(error, dict) and error.get("message")
                ]
                if messages:
                    logging.error(f"Organisation {x} insertion failed: {'; '.join(messages)}")
                else:
                    logging.error(f"Organisation {x} insertion failed:", formatted)


def mapTransportMode(verkko):
    match verkko:
        case '1':
            return 'bus'
        case '2':
            return 'metro'
        case '3':
            return 'tram'
        case '4':
            return 'rail'
        case '5':
            return 'water'
        case _:
            return 'bus'

def mapStopModel(jore3model):
    match jore3model:
        case '1':
            return 'pullOut' # syvennys
        case '2':
            return 'busBulb' # uloke
        case '4':
            return 'inLane'  # ajorata
        case _:
            return 'other'   # '3' muu

def mapStopType(jore3type):
    match jore3type:
        case '01':
            return 'glass'
        case '02':
            return 'steel'
        case '04':
            return 'post'
        case '05':
            return 'urban'
        case '06':
            return 'concrete'
        case '07':
            return 'wooden'
        case _:
            return 'virtual'

def mapStopElectricity(jore3elec):
    match jore3elec:
        case '01':
            return 'none'
        case '02':
            return 'continuous'
        case _:
            return 'light'

def mapStopCondition(jore3condition):
    match jore3condition:
        case '01':
            return 'good'
        case '02':
            return 'mediocre'
        case _:
            return 'bad'

def mapBoolean(jore3value):
    if jore3value is None:
        return False
    if isinstance(jore3value, bool):
        return jore3value
    normalized = str(jore3value).strip().lower()
    return normalized in ('1', '01', 'true', 't', 'yes', 'y')

def mapOptionalBoolean(jore3value):
    if jore3value is None:
        return None
    return mapBoolean(jore3value)

def mapAccessibilityLevel(jore3row):
    if jore3row.get('esteeton_kulku') is not None:
        return 'mostlyAccessible' if mapBoolean(jore3row.get('esteeton_kulku')) else 'partiallyInaccessible'
    if jore3row.get('esteettomyys') is not None:
        return 'mostlyAccessible' if mapBoolean(jore3row.get('esteettomyys')) else 'inaccessible'
    return 'unknown'

def mapGuidanceType(jore3row):
    if mapBoolean(jore3row.get('varoitusalue')) or mapBoolean(jore3row.get('erotus_varoitusalue')):
        return 'other'
    if jore3row.get('varoitusalue') is None and jore3row.get('erotus_varoitusalue') is None:
        return None
    return 'none'

def mapMapType(jore3row):
    if jore3row.get('kartat_hsl') is not None or jore3row.get('kartat_hkl') is not None:
        return 'other'
    return None

def mapShelterWidth(jore3row):
    shelterType = jore3row.get('katos')
    if shelterType is None:
        return None
    match shelterType:
            case '1':
                return 'wide'
            case '2':
                return 'narrow'
            case _:
                return 'other'

def mapShelterOwner(ownerCode, organisations):
    match ownerCode:
        case '01':
            return organisations['Helsinki']
        case '02':
            return organisations['Espoo']
        case '03':
            return organisations['Vantaa']
        case '04':
            return organisations['Kauniainen']
        case '05':
            return organisations['Kirkkonummi']
        case '06':
            return organisations['Kerava']
        case '07':
            return organisations['Sipoo']
        case '08':
            return organisations['Finavia']
        case '09':
            return organisations['ELY']
        case '10':
            return organisations['JDC']
        case '11':
            return organisations['CC']
#        case '12':
#            return organisations['Muu']
        case '13':
            return organisations['HKL']
        case '14':
            return organisations['Järvenpää']
        case '15':
            return organisations['Tuusula']
        case _:
            return None

def mapInfoUpkeep(ownerCode, organisations):
    match ownerCode:
        case '01':
            return organisations['Espoo']
        case '02':
            return organisations['HKL']
        case '03':
            return organisations['Vantaa']
        case '04':
            return organisations['Mediaterra']
        case '05':
            return organisations['JDC']
        case '06':
            return organisations['CC']
        case '07':
            return organisations['Finavia']
        case '08':
            return organisations['Sipoo']
        case '09':
            return organisations['Kirkkonummi']
        case '10':
            return organisations['Kauniainen']
        case '11':
            return organisations['Kerava']
        case '12':
            return organisations['HSL']
        case '13':
            return organisations['VR']
        case '14':
            return organisations['ELY']
        case '15':
            return organisations['Tuusula']
        case '16':
            return organisations['Nurmijärvi']
        case '17':
            return organisations['Siuntio']
#        case '18':
#            return organisations['Muu']
        case '19':
            return organisations['PVP']
        case '20':
            return organisations['BeStones']
        case '21':
            return organisations['Prodecor']
        case _:
            return None

def mapShelterUpkeep(ownerCode, organisations):
    match ownerCode:
        case '01':
            return organisations['Espoo']
        case '02':
            return organisations['Vantaa']
        case '03':
            return organisations['Kirkkonummi']
        case '04':
            return organisations['Sipoo']
        case '05':
            return organisations['Kauniainen']
        case '06':
            return organisations['Kerava']
        case '07':
            return organisations['Finavia']
        case '08':
            return organisations['HKL']
        case '09':
            return organisations['HKR']
        case '10':
            return organisations['VR']
        case '11':
            return organisations['ELY']
        case '12':
            return organisations['Tuusula']
        case '13':
            return organisations['Nurmijärvi']
        case '14':
            return organisations['Siuntio']
#        case '15':
#            return organisations['Muu']
        case '16':
            return organisations['Liikennevirasto']
        case '17':
            return organisations['Järvenpää']
#        case '18':
#            return organisations['Yksityistie']
        case _:
            return None

def mapStopOwner(ownerCode):
    match ownerCode:
        case '01' | '02' | '03' | '04' | '05' | '06' | '07' | '14' | '15':
            return 'municipality'
        case '08':
            return 'finavia'
        case '09':
            return 'ely'
        case _:
            return 'other'

def toFloat(value):
    jsonval = json.dumps(value)
    if jsonval != 'null':
        return float(jsonval)
    return None

def getShelterEquipment(jore3row):
    # Build the shared shelter payload once; first shelter gets shelterExternalId separately.
    baseShelterEquipment = {
        "enclosed": jore3row['pysakkityyppi'] == '01' or jore3row['pysakkityyppi'] == '02',
        "shelterType": mapStopType(jore3row['pysakkityyppi']),
        "shelterElectricity": mapStopElectricity(jore3row['sahko']),
        "shelterLighting": mapBoolean(jore3row['valaistus']),
        "shelterCondition": mapStopCondition(jore3row['katos_kunto']),
        "timetableCabinets": toFloat(jore3row['kpl_lisavarusteet']) if jore3row['lisavarusteet'] == '01' else 0,
        "trashCan": mapBoolean(jore3row['roska_astia']),
        "shelterHasDisplay": mapBoolean(jore3row['nayttolaitteet']),
        "bicycleParking": jore3row['lisavarusteet'] == '03' or jore3row['lisavarusteet'] == '04',
        "leaningRail": jore3row.get('takakaide_korkeus') is not None,
        "outsideBench": mapBoolean(jore3row.get('penkki')),
        "shelterFasciaBoardTaping": jore3row['runkolinjavarustus'] is not None and jore3row['ilme'] == '02',
        "stepFree": mapBoolean(jore3row.get('esteeton_kulku')),
        # "seats": N/A,  # Not tracked in Jore4
    }

    shelterCount = jore3row['kpl_pysakkityyppi'] or 0
    if shelterCount == 0:
        return None

    firstShelter = {
        "shelterExternalId": str(jore3row.get('jcd_nro') or '') + str(jore3row.get('cc_nro') or ''),
        **baseShelterEquipment
    }
    shelterEquipment = [firstShelter] + [baseShelterEquipment.copy() for _ in range(shelterCount - 1)]
    for shelterNumber, shelter in enumerate(shelterEquipment, start = 1):
        shelter["shelterNumber"] = shelterNumber
    return shelterEquipment

def getHslAccessibilityProperties(jore3row):
    hslAccessibilityProperties = {
        "accessibilityLevel": mapAccessibilityLevel(jore3row),
        "curbBackOfRailDistance": toFloat(jore3row['korotus_ajorataan']),
        "curbDriveSideOfRailDistance": None,
        "curvedStop": None,
        "endRampSlope": None,
        "guidanceStripe": mapOptionalBoolean(jore3row.get('erotus_varoitusalue')),
        "guidanceTiles": mapOptionalBoolean(jore3row.get('varoitusalue')),
        "guidanceType": mapGuidanceType(jore3row),
        #"id": None,
        "lowerCleatHeight": toFloat(jore3row['alapiena_korkeus']),
        "mapType": mapMapType(jore3row),
        "pedestrianCrossingRampType": None,
        "platformEdgeWarningArea": mapBoolean(jore3row['varoitusalue']),
        "serviceAreaLength": toFloat(jore3row.get('syvyys')),
        "serviceAreaStripes": mapOptionalBoolean(jore3row.get('erotus_odotusalue')),
        "serviceAreaWidth": toFloat(jore3row.get('min_leveys')),
        "shelterLaneDistance": None,
        "shelterType": mapShelterWidth(jore3row),
        "sidewalkAccessibleConnection": mapOptionalBoolean(jore3row.get('esteeton_kulku')),
        "stopAreaLengthwiseSlope": toFloat(jore3row['pituuskaltevuus']),
        "stopAreaSideSlope": toFloat(jore3row['sivukaltevuus']),
        "stopAreaSurroundingsAccessible": mapBoolean(jore3row['esteeton_kulku']),
        "stopElevationFromRailTop": toFloat(jore3row.get('korotus_ajorataan')),
        "stopElevationFromSidewalk": toFloat(jore3row['korotus_kaytavaan']),
        "stopType": mapStopModel(jore3row['pysakin_malli']),
        "structureLaneDistance": None
    }

    return hslAccessibilityProperties

def getAccessibilityLimitations(jore3row):
    luokkaIs1 = "TRUE" if jore3row['luokka'] == 1 else "FALSE"
    limitations = {
        'visualSignsAvailable': 'UNKNOWN',
        "audibleSignalsAvailable": 'UNKNOWN',
        "escalatorFreeAccess": 'UNKNOWN',
        #"id": None,
        "liftFreeAccess": 'UNKNOWN',
        "stepFreeAccess": luokkaIs1,
        "wheelchairAccess": luokkaIs1
    }

    return limitations

def getOrganisations(jore3row, jore4_organisations):
    organisations = []
    ownerOrgId = mapShelterOwner(jore3row['katoksen_omistaja'], jore4_organisations)
    if ownerOrgId:
        organisations.append({
            "organisationRef": [ownerOrgId],
            "relationshipType": "owner"
        })
    upkeepOrgId = mapShelterUpkeep(jore3row['kunnossapito'], jore4_organisations)
    if upkeepOrgId:
        organisations.append({
            "organisationRef": [upkeepOrgId],
            "relationshipType": "shelterMaintenance"
        })
    infoUpkeepOrgId = mapInfoUpkeep(jore3row['infonhoito'], jore4_organisations)
    if infoUpkeepOrgId:
        organisations.append({
            "organisationRef": [infoUpkeepOrgId],
            "relationshipType": "infoUpkeep"
        })
    return organisations

def quayInputForJore4Stop(jore3row, label, validityStart, validityEnd, lon, lat, organisations):
    pyslaituri = jore3row['pyslaituri']

    return {
      "publicCode": label,
      "privateCode": {
        "value": jore3row['soltunnus'],
        "type": 'HSL/JORE-3'
      },
      "description": {
        "lang": "fin",
        "value": jore3row['pyspaikannimi']
      },
      "geometry": {
          "type": "Point",
          "coordinates": [lon, lat]
      },
      "alternativeNames": [
        {
          "name": {
            "value": jore3row['pyspaikannimir'],
            "lang": 'swe'
          },
          "nameType": "other"
        }
      ],
      "keyValues": [
        {
            "key": "elyNumber",
            "values": [jore3row['elynumero']]
        },
        {
            "key": "stopState",
            "values": ["OutOfOperation"] if jore3row['selite'] == 'ei käytössä' else ["InOperation"]
        },
        {
            "key": "mainLine",
            "values": ["true"] if jore3row['runkolinjavarustus'] is not None else ["false"]
        },
        {
            "key": "virtual",
            "values": ["false"]
        },
        {
            "key": "postalCode",
            "values": [jore3row['postinro']]
        },
        {
            "key": "functionalArea",
            "values": [str(jore3row['pyssade'])]
        },
        {
            "key": "streetAddress",
            "values": [jore3row['pysosoite']]
        },
        {
            "key": "stopOwner",
            "values": [mapStopOwner(jore3row['katoksen_omistaja'])]
        },
        {
            "key": "priority",
            "values": ['10']
        },
        {
            "key": "validityStart",
            "values": [validityStart]
        },
        {
            "key": "validityEnd",
            "values": [validityEnd]
        }
      ],
      "accessibilityAssessment": {
        #"id": None,
        "hslAccessibilityProperties": getHslAccessibilityProperties(jore3row),
        "limitations": getAccessibilityLimitations(jore3row)
      },
      "placeEquipments": {
        "shelterEquipment": getShelterEquipment(jore3row),
        "generalSign": {
          "numberOfFrames": toFloat(jore3row['kpl_kilvet']),
          "signContentType": "TransportModePoint" if pyslaituri is not None else None,
          "note": {
            "lang": "fin",
            "value": jore3row['selite']
          },
          "content": {
            "value": pyslaituri
          } if pyslaituri is not None else None
        }
      },
      "organisations": getOrganisations(jore3row, organisations)
    }

def update_stop_place(lat, lon, validityStart, validityEnd, jore3result, quayInput, transportMode):
  stopMutation2 = """
    mutation AddStopPlace(
        $privateCode: String!,
        $stopName: String!,
        $shortName: String,
        $longName: String,
        $stopNameSwe: String,
        $shortNameSwe: String,
        $longNameSwe: String,
        $validityStart: String,
        $validityEnd: String,
        $coordinates: stop_registry_Coordinates,
        $quays: [stop_registry_QuayInput],
        $transportMode: stop_registry_TransportModeType
    ) {
    stop_registry {
        mutateStopPlace(
        StopPlace: {
            geometry: { type: Point, coordinates: $coordinates },
            alternativeNames: [
                { name: {lang: "fin", value: $longName}, nameType: alias },
                { name: {lang: "swe", value: $longNameSwe}, nameType: alias },
                { name: {lang: "swe", value: $stopNameSwe}, nameType: translation }
            ],
            name: {lang: "fin", value: $stopName},
            privateCode: {value: $privateCode, type: "HSL/JORE-3"},
            keyValues: [
              { key: "validityStart", values: [$validityStart] },
              { key: "validityEnd", values: [$validityEnd] }
            ],
            quays: $quays,
            transportMode: $transportMode
        }) {
        id
        quays {
            publicCode
            id            
        }
        }
    }
    }
    """

  variables2 = {
      "privateCode": jore3result['pysalueid'],
      "stopName": jore3result['pysnimi'],
      "longName": jore3result['pysnimipitka'],
      "stopNameSwe": jore3result['pysnimir'],
      "longNameSwe": jore3result['pysnimipitkar'],
      "coordinates": [lon, lat],
      "validityStart": validityStart,
      "validityEnd": validityEnd,
      "quays": quayInput,
      "transportMode": transportMode
  }

  headers = {'content-type': 'application/json; charset=UTF-8',
                'x-hasura-admin-secret': secret}

  max_retries = 5
  for attempt in range(max_retries):
    try:
      response = requests.post(graphql, headers=headers, json={"query": stopMutation2, "variables": variables2}, timeout=120)
      formatted = response.json()
    except requests.exceptions.Timeout:
      if attempt < max_retries - 1:
        wait = 2 ** (attempt + 1)
        logging.warning(f"Request timeout for stop place {jore3result['pysalueid']}, retrying in {wait}s (attempt {attempt + 1}/{max_retries})")
        time.sleep(wait)
        continue
      else:
        logging.error(f"Stop place {jore3result['pysalueid']} failed after {max_retries} attempts (timeout)")
        return {}


    # Check for retryable errors (timeouts, remote schema errors)
    errors = formatted.get("errors") if isinstance(formatted, dict) else None
    if errors:
      if any("timeout" in (e.get("message", "") or "").lower() or
                      "remote-schema-error" in str(e.get("extensions", {}).get("code", "")).lower()
                      for e in errors):
        if attempt < max_retries - 1:
          wait = 2 ** (attempt + 1)
          logging.warning(f"Retryable error for stop place {jore3result['pysalueid']}, retrying in {wait}s (attempt {attempt + 1}/{max_retries})")
          time.sleep(wait)
          continue
        else:
          logging.error(f"Stop place {jore3result['pysalueid']} failed after {max_retries} attempts; response: {formatted}")
          return {}

      logging.error(f"Stop place {jore3result['pysalueid']} update failed; response: {formatted}")
      return {}


    data = formatted.get("data") if isinstance(formatted, dict) else None
    if data:
      stop_place = first_mutation_result(
          data.get("stop_registry", {}).get("mutateStopPlace")
      )
      if stop_place:
        return stop_place.get("quays", [])

      logging.error(f"Stop place {jore3result['pysalueid']} update returned no stop place: {formatted}")
      return {}

    if errors:
      logging.error(errors[0].get("message", f"Stop place {jore3result['pysalueid']} update failed!"))

    return {}

  return {}


def run_import():
    startTime = time.perf_counter()

    logging.info(f"Loading Jore4 stop points...")
    j4stopPoints = get_jore4_stop_points()
    logging.info(f"Found {len(j4stopPoints)} stop points")
    numJ4StopPointsRead = sum(len(points) for points in j4stopPoints.values())
    added = 0

    logging.info(f"Loading Jore3 stops...")
    j3stopPlaces = get_jore3_stops()
    numJ3StopAreas = len(j3stopPlaces)
    numJ3StopsRead = sum(len(stops) for stops in j3stopPlaces.values())
    logging.info(f"Found {numJ3StopAreas} stop places grouped by area")
    index = 0
    stopPlaceUpdateAttempts = 0
    stopPlaceUpdateSuccesses = 0
    stopPointUpdateAttempts = 0
    stopPointUpdateSuccesses = 0
    stopPointUpdateFailures = 0

    organisations = get_jore4_organisations()
    insert_missing_organisations(organisations)

    for j3StopArea in get_jore3_stop_areas():
        index += 1
        if index % 100 == 1:
            logging.info(f"Handling stop area {index} / {numJ3StopAreas}")
        quayInput = []
        latCoords = []
        lonCoords = []
        validityStarts = []
        validityEnds = []
        lastJ3Stop = None
        try:
            for j3stop in j3stopPlaces[j3StopArea['pysalueid']]:
                try:
                    solkirjain = j3stop.get('solkirjain')
                    sollistunnus = j3stop.get('sollistunnus')
                    if not solkirjain or not sollistunnus:
                        logging.warning(f"Skipping stop {index} {j3StopArea['pysalueid']} / {j3stop['soltunnus']}: solkirjain={solkirjain}, sollistunnus={sollistunnus}")
                        continue
                    stopLabel = solkirjain + sollistunnus
                    if not stopLabel in j4stopPoints:
                        logging.info(f"Stop {index} {j3StopArea['pysalueid']} / {j3stop['soltunnus']}: stop label {stopLabel} not found in jore4stopPoints")
                        continue
                    if len(j4stopPoints[stopLabel]) > 1:
                        candidate_lines = []
                        for candidate in j4stopPoints[stopLabel]:
                            candidate_lines.append(
                                f"    prio={candidate.get('priority')} validity={candidate.get('validity_start')}..{candidate.get('validity_end')} loc=({candidate.get('lat')},{candidate.get('lon')})"
                            )
                        logging.warning(
                            f"Stop {index} {j3StopArea['pysalueid']} / {j3stop['soltunnus']}: label {stopLabel} has {len(j4stopPoints[stopLabel])} jore4 matches\n"
                            + "\n".join(candidate_lines)
                        )
                    j4stopPoint = j4stopPoints[stopLabel][0]
                    lat = j4stopPoint['lat']
                    lon = j4stopPoint['lon']
                    validityStart = j4stopPoint['validity_start']
                    validityEnd = j4stopPoint['validity_end']
                    quayInput.append(quayInputForJore4Stop(j3stop, j4stopPoint['label'], validityStart, validityEnd,
                                                           lon, lat, organisations))
                    latCoords.append(lat)
                    lonCoords.append(lon)
                    validityStarts.append(validityStart)
                    validityEnds.append(validityEnd)
                    lastJ3Stop = j3stop
                except Exception as e:
                    logging.exception(f"Failed to handle stop {index} {j3StopArea['pysalueid']} / {j3stop['soltunnus']}: {j3stop['pysnimi']}:\n{e}")
            if (len(lonCoords) > 0 and len(latCoords) > 0 and len(validityStarts) > 0 and len(validityEnds) > 0):

                # Average coordinates of quays for the stop place
                stopPlaceLon = sum(lonCoords) / len(lonCoords)
                stopPlaceLat = sum(latCoords) / len(latCoords)

                # Use min / max validity period of the stop points for the stop place
                stopPlaceValidityStart = min(validityStarts)
                stopPlaceValidityEnd = max(validityEnds)

                stopPlaceUpdateAttempts += 1
                netexIds = update_stop_place(stopPlaceLat, stopPlaceLon, stopPlaceValidityStart, stopPlaceValidityEnd,
                                             lastJ3Stop, quayInput, mapTransportMode(j3StopArea['verkko']))
                if (netexIds):
                    stopPlaceUpdateSuccesses += 1
                    added += 1
                    for netexAssociation in netexIds:
                        stopPointUpdateAttempts += 1
                        if update_stop_point(netexAssociation['publicCode'], netexAssociation['id']):
                            stopPointUpdateSuccesses += 1
                        else:
                            stopPointUpdateFailures += 1

        except Exception as e:
            logging.exception(f"Failed to handle stop area {j3StopArea['pysalueid']}: {j3StopArea['nimi']}")

    logging.info(f"Added {added} stop places")
    duration = time.perf_counter() - startTime
    minutes, seconds = divmod(int(duration), 60)
    logging.info(f"Import took {minutes} minutes {seconds} seconds")

    if should_log_result_counts("read"):
        logging.info(
            "Debug read counts: jore4_stop_point_labels=%s jore4_stop_points=%s jore3_stop_areas=%s jore3_stops=%s iterated_stop_areas=%s",
            len(j4stopPoints),
            numJ4StopPointsRead,
            numJ3StopAreas,
            numJ3StopsRead,
            index,
        )

    if should_log_result_counts("updated"):
        logging.info(
            "Debug update counts: stop_place_attempts=%s stop_place_successes=%s stop_point_attempts=%s stop_point_successes=%s stop_point_failures=%s",
            stopPlaceUpdateAttempts,
            stopPlaceUpdateSuccesses,
            stopPointUpdateAttempts,
            stopPointUpdateSuccesses,
            stopPointUpdateFailures,
        )

    return added


def main():
    run_import()


if __name__ == "__main__":
    main()

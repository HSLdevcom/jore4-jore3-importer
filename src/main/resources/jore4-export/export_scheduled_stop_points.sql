-- A Jore 3 stop may have multiple rows with the same short id. Only one stop per short id
-- is exported: the row with the smallest external id is the representative row, and the
-- ELY numbers and external ids of all rows are returned so that the stop can be matched
-- with Digiroad.
--
-- The vehicle mode(s) of the stop are derived from the network types of the Jore 3
-- infrastructure links which start or end at any of the stop's nodes (`network_types`,
-- ordered by link count). This is needed because the Jore 3 stop type (pystyyppi) only
-- distinguishes bus and tram stops, and e.g. metro and train stations are not found from
-- Digiroad (they don't have ELY numbers).
--
-- A stop is exported if it has an ELY number (bus and tram stops found from Digiroad),
-- or if it is located on a non-road network (tram, metro, train or ferry stops).
WITH stop_links AS (
    SELECT sq1.scheduled_stop_point_short_id AS short_id, l.infrastructure_link_id, l.infrastructure_network_type
    FROM network.scheduled_stop_points sq1
    JOIN infrastructure_network.infrastructure_links l
        ON l.infrastructure_link_start_node = sq1.infrastructure_node_id
    UNION
    SELECT sq1.scheduled_stop_point_short_id AS short_id, l.infrastructure_link_id, l.infrastructure_network_type
    FROM network.scheduled_stop_points sq1
    JOIN infrastructure_network.infrastructure_links l
        ON l.infrastructure_link_end_node = sq1.infrastructure_node_id
),
stop_link_counts AS (
    SELECT short_id, infrastructure_network_type, COUNT(*) AS link_count
    FROM stop_links
    WHERE infrastructure_network_type <> 'unknown'
    GROUP BY short_id, infrastructure_network_type
),
stop_network_types AS (
    SELECT
        short_id,
        string_agg(infrastructure_network_type, ',' ORDER BY link_count DESC, infrastructure_network_type)
            AS network_types,
        bool_or(infrastructure_network_type <> 'road') AS has_non_road_network
    FROM stop_link_counts
    GROUP BY short_id
)
SELECT
    (
        SELECT string_agg(
            COALESCE(sq1.scheduled_stop_point_ext_id, ''),
            ',' ORDER BY sq1.usage_in_routes DESC, sq1.scheduled_stop_point_id)
        FROM network.scheduled_stop_points sq1
        WHERE sq1.scheduled_stop_point_short_id = s.scheduled_stop_point_short_id
    ) AS external_id,
    (
        SELECT string_agg(
            COALESCE(sq1.scheduled_stop_point_ely_number::text, ''),
            ',' ORDER BY sq1.usage_in_routes DESC, sq1.scheduled_stop_point_id)
        FROM network.scheduled_stop_points sq1
        WHERE sq1.scheduled_stop_point_short_id = s.scheduled_stop_point_short_id
    ) AS ely_number,
    snt.network_types AS network_types,
    s.scheduled_stop_point_ext_id AS representative_external_id,
    n.infrastructure_node_location AS location,
    s.scheduled_stop_point_name AS name,
    s.scheduled_stop_point_short_id AS short_id,
    s.vehicle_mode AS vehicle_mode,
    np.network_place_ext_id AS timing_place_label
FROM network.scheduled_stop_points s
JOIN infrastructure_network.infrastructure_nodes n USING (infrastructure_node_id)
LEFT JOIN network.network_places np USING (network_place_id)
LEFT JOIN stop_network_types snt ON snt.short_id = s.scheduled_stop_point_short_id
WHERE LENGTH(s.scheduled_stop_point_short_id) > 4
    AND (
        EXISTS (
            SELECT 1
            FROM network.scheduled_stop_points sq1
            WHERE sq1.scheduled_stop_point_short_id = s.scheduled_stop_point_short_id
                AND sq1.scheduled_stop_point_ely_number IS NOT NULL
        )
        OR snt.has_non_road_network
    )
    AND s.scheduled_stop_point_ext_id=(
        SELECT MIN(sp.scheduled_stop_point_ext_id)
        FROM network.scheduled_stop_points sp
        WHERE sp.scheduled_stop_point_short_id=s.scheduled_stop_point_short_id
)

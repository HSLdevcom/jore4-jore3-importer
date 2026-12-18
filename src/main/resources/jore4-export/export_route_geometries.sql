-- The route geometry is built only from the Jore 3 infrastructure links whose network
-- type matches the network type of the line (e.g. only tram_track links for tram routes).
-- The network type of the line is returned so that the route geometry can be matched
-- against the Jore 4 infrastructure links of the corresponding vehicle mode.
SELECT
    rdo.network_route_direction_id AS route_direction_id,
    rdo.network_route_direction_ext_id as route_direction_ext_id,
    rdo.network_route_jore4_id AS route_jore4_id,
    lo.infrastructure_network_type AS network_type,
    network_route_direction_shape
FROM network.network_route_directions rdo
INNER JOIN network.network_routes ro ON ro.network_route_id = rdo.network_route_id
INNER JOIN network.network_lines lo ON lo.network_line_id = ro.network_line_id
CROSS JOIN LATERAL (
    SELECT ST_MakeLine(ST_Force2D(compound_geog::geometry)) FROM (
        SELECT coalesce(ls.infrastructure_link_shape, l.infrastructure_link_geog) AS compound_geog
        FROM network.network_route_directions rd
        INNER JOIN network.network_route_links rl ON rl.network_route_direction_id = rd.network_route_direction_id
        INNER JOIN infrastructure_network.infrastructure_links l ON l.infrastructure_link_id = rl.infrastructure_link_id
        LEFT JOIN infrastructure_network.infrastructure_link_shapes ls ON ls.infrastructure_link_id = l.infrastructure_link_id
        WHERE
            rd.network_route_direction_id = rdo.network_route_direction_id
            AND l.infrastructure_network_type = lo.infrastructure_network_type
        ORDER BY rl.network_route_link_order
    ) links ) network_route_direction_shape
WHERE
    network_route_direction_shape IS NOT NULL
    AND rdo.network_route_jore4_id IS NOT NULL
    AND lo.infrastructure_network_type <> 'unknown'
ORDER BY rdo.network_route_direction_valid_date_range DESC;

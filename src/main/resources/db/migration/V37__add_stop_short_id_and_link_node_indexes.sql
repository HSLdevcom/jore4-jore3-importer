-- Speeds up the Jore 4 scheduled stop point export, which groups stops by short id
-- and resolves the infrastructure links starting or ending at the stop nodes.
CREATE INDEX scheduled_stop_points_short_id_idx
    ON network.scheduled_stop_points (scheduled_stop_point_short_id);

CREATE INDEX infrastructure_links_start_node_idx
    ON infrastructure_network.infrastructure_links (infrastructure_link_start_node);

CREATE INDEX infrastructure_links_end_node_idx
    ON infrastructure_network.infrastructure_links (infrastructure_link_end_node);

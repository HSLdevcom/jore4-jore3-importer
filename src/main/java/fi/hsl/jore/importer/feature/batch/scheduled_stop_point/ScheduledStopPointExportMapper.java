package fi.hsl.jore.importer.feature.batch.scheduled_stop_point;

import static fi.hsl.jore.importer.feature.batch.util.JdbcUtil.getOptionalString;

import fi.hsl.jore.importer.config.jooq.converter.geometry.GeometryConverter;
import fi.hsl.jore.importer.feature.common.converter.IJsonbConverter;
import fi.hsl.jore.importer.feature.common.dto.field.MultilingualString;
import fi.hsl.jore.importer.feature.common.dto.field.generated.ExternalId;
import fi.hsl.jore.importer.feature.infrastructure.network_type.dto.NetworkType;
import fi.hsl.jore.importer.feature.jore4.entity.VehicleMode;
import fi.hsl.jore.importer.feature.network.scheduled_stop_point.dto.ImporterScheduledStopPoint;
import jakarta.annotation.Nullable;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Objects;
import org.apache.commons.lang3.StringUtils;
import org.locationtech.jts.geom.Geometry;
import org.locationtech.jts.geom.Point;
import org.springframework.jdbc.core.RowMapper;

/** Maps a result set row into an {@link ImporterScheduledStopPoint} object. */
public class ScheduledStopPointExportMapper implements RowMapper<ImporterScheduledStopPoint> {

    public static final String SQL_PATH = "classpath:jore4-export/export_scheduled_stop_points.sql";
    private static final GeometryConverter POINT_CONVERTER = new GeometryConverter(Geometry.TYPENAME_POINT);

    private final IJsonbConverter jsonConverter;

    public ScheduledStopPointExportMapper(final IJsonbConverter jsonConverter) {
        this.jsonConverter = jsonConverter;
    }

    @Override
    public ImporterScheduledStopPoint mapRow(final ResultSet resultSet, final int rowNumber) throws SQLException {
        final List<String> externalIdValues = csvToValues(resultSet.getString("external_id"));
        final List<String> elyNumberValues = csvToValues(resultSet.getString("ely_number"));
        if (externalIdValues.size() != elyNumberValues.size()) {
            throw new SQLException("External ID and ELY number CSV values have different lengths");
        }

        final List<ExternalId> externalIds = new ArrayList<>();
        final List<Long> elyNumbers = new ArrayList<>();
        for (int index = 0; index < externalIdValues.size(); index++) {
            final String externalIdValue = externalIdValues.get(index);
            final String elyNumberValue = elyNumberValues.get(index);
            if (StringUtils.isBlank(externalIdValue) || StringUtils.isBlank(elyNumberValue)) {
                continue;
            }

            externalIds.add(ExternalId.of(externalIdValue.trim()));
            elyNumbers.add(Long.parseLong(elyNumberValue.trim()));
        }

        return ImporterScheduledStopPoint.of(
                externalIds,
                elyNumbers,
                pointFromDatabaseObject(resultSet.getObject("location")),
                jsonConverter.fromJson(resultSet.getString("name"), MultilingualString.class),
                getOptionalString(resultSet, "short_id"),
                getOptionalString(resultSet, "timing_place_label"),
                VehicleMode.valueOf(resultSet.getString("vehicle_mode").toUpperCase(Locale.ROOT)),
                csvToValues(resultSet.getString("network_types")).stream()
                        .filter(StringUtils::isNotBlank)
                        .map(networkType -> VehicleMode.of(NetworkType.of(networkType.trim())))
                        .filter(vehicleMode -> vehicleMode != VehicleMode.UNKNOWN)
                        .distinct()
                        .toList(),
                getOptionalString(resultSet, "representative_external_id")
                        .filter(StringUtils::isNotBlank)
                        .map(externalId -> ExternalId.of(externalId.trim())));
    }

    private static List<String> csvToValues(final String csvString) {
        if (StringUtils.isBlank(csvString)) {
            return Collections.emptyList();
        }

        return Arrays.asList(csvString.split(",", -1));
    }

    private Point pointFromDatabaseObject(@Nullable final Object databaseObject) throws SQLException {
        if (databaseObject == null) {
            throw new SQLException("Cannot parse location because the result set contained null value");
        }

        return (Point) Objects.requireNonNull(POINT_CONVERTER.from(databaseObject));
    }
}

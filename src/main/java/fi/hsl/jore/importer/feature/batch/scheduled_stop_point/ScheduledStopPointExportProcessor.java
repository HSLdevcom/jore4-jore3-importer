package fi.hsl.jore.importer.feature.batch.scheduled_stop_point;

import fi.hsl.jore.importer.feature.common.dto.field.generated.ExternalId;
import fi.hsl.jore.importer.feature.digiroad.entity.DigiroadStop;
import fi.hsl.jore.importer.feature.digiroad.service.DigiroadStopService;
import fi.hsl.jore.importer.feature.jore4.entity.Jore4ClosestInfrastructureLink;
import fi.hsl.jore.importer.feature.jore4.entity.Jore4ScheduledStopPoint;
import fi.hsl.jore.importer.feature.jore4.entity.Jore4ScheduledStopPointDirection;
import fi.hsl.jore.importer.feature.jore4.entity.VehicleMode;
import fi.hsl.jore.importer.feature.jore4.repository.IJore4InfrastructureNetworkRepository;
import fi.hsl.jore.importer.feature.network.scheduled_stop_point.dto.ImporterScheduledStopPoint;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.batch.infrastructure.item.ItemProcessor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

/**
 * Combines the stop information imported from Jore 3 and Digiroad, and creates a new {@link Jore4ScheduledStopPoint}
 * object which can be inserted into the Jore 4 database.
 *
 * <p>The candidate vehicle modes of a stop are the modes of the Jore 3 infrastructure networks the stop is located on
 * (see {@link ImporterScheduledStopPoint#networkVehicleModes()}), so that e.g. a metro station is never bound to a bus
 * link. The modes listed by the matching Digiroad stop are tried first. If the stop isn't located on any Jore 3
 * infrastructure link, the vehicle modes of the Digiroad stop are used as such.
 *
 * <p>For each ELY number of the stop, the candidate vehicle modes are tried in order and the first one that resolves to
 * an infrastructure link and a direction is used:
 *
 * <ul>
 *   <li>Bus: the Digiroad link is used if it is a <code>generic_bus</code> link, with the Digiroad direction.
 *   <li>Other modes (tram, metro, train and ferry): the closest infrastructure link of the corresponding generic
 *       vehicle submode (e.g. <code>generic_metro</code>) to the Jore 3 location is used. The direction is resolved
 *       with PostGIS, or taken from the link itself if it is one-way.
 * </ul>
 *
 * <p>If no Digiroad stop is found with any of the ELY numbers (e.g. metro and train stations don't have one), the
 * non-bus network vehicle modes are resolved with the closest link, using the representative external id of the stop.
 * Bus stops always require a Digiroad stop.
 */
@Component
public class ScheduledStopPointExportProcessor
        implements ItemProcessor<ImporterScheduledStopPoint, Jore4ScheduledStopPoint> {

    private static final Logger LOGGER = LoggerFactory.getLogger(ScheduledStopPointExportProcessor.class);

    private static final int DEFAULT_PRIORITY = 10;

    // The validity period is hard coded here because it was requested by
    // the customer. The idea was that these weird dates would make it easier to
    // find scheduled stop points which are imported from Jore 3 and are valid until
    // further notice.
    private static final LocalDate DEFAULT_VALIDITY_START = LocalDate.of(1990, 1, 1);
    private static final LocalDate DEFAULT_VALIDITY_END = LocalDate.of(2051, 1, 1);

    private final DigiroadStopService digiroadStopService;
    private final IJore4InfrastructureNetworkRepository infrastructureNetworkRepository;

    @Autowired
    public ScheduledStopPointExportProcessor(
            final DigiroadStopService digiroadStopService,
            final IJore4InfrastructureNetworkRepository infrastructureNetworkRepository) {
        this.digiroadStopService = digiroadStopService;
        this.infrastructureNetworkRepository = infrastructureNetworkRepository;
    }

    @Override
    public Jore4ScheduledStopPoint process(final ImporterScheduledStopPoint importerStop) throws Exception {
        LOGGER.info("Processing stop point in Importer's database: {}", importerStop);

        final List<ExternalId> externalIds = importerStop.externalIds();
        final List<Long> elyNumbers = importerStop.elyNumbers();

        if (externalIds.size() != elyNumbers.size()) {
            LOGGER.error(
                    "Error processing the the stop with short ID: {}. The amount of external IDs {} differs from the "
                            + "amount of ELY numbers {} which blocks processing any further.",
                    importerStop.shortId(),
                    externalIds.size(),
                    elyNumbers.size());
            return null;
        }

        final List<VehicleMode> networkVehicleModes = importerStop.networkVehicleModes();
        boolean digiroadStopFound = false;

        for (int index = 0; index < elyNumbers.size(); index++) {
            final ExternalId externalId = externalIds.get(index);
            final Long elyNumber = elyNumbers.get(index);

            final Optional<DigiroadStop> digiroadStopContainer = digiroadStopService.findByNationalId(elyNumber);
            if (digiroadStopContainer.isEmpty()) {
                continue;
            }

            final DigiroadStop digiroadStop = digiroadStopContainer.get();
            LOGGER.info("Found Digiroad stop: {}", digiroadStop);
            digiroadStopFound = true;

            final String context = String.format(
                    "Stop point with short ID: %s, elyNumber %s, Digiroad stop %s",
                    importerStop.shortId().get(), elyNumber, digiroadStop.digiroadStopId());

            if (externalId.value().isBlank()) {
                LOGGER.info("{} doesn't have an external id", context);
                continue;
            }

            final List<VehicleMode> digiroadVehicleModes =
                    digiroadStop.vehicleModes().stream().distinct().toList();
            if (digiroadVehicleModes.size() > 1) {
                LOGGER.info("{} has multiple vehicle modes: {}", context, digiroadVehicleModes);
            }

            final List<VehicleMode> vehicleModes = candidateVehicleModes(networkVehicleModes, digiroadVehicleModes);
            for (final VehicleMode vehicleMode : vehicleModes) {
                final Optional<Jore4ScheduledStopPoint> jore4Stop =
                        resolveForMode(importerStop, externalId, Optional.of(digiroadStop), vehicleMode, context);
                if (jore4Stop.isPresent()) {
                    LOGGER.info("Created scheduled stop point: {}", jore4Stop.get());
                    return jore4Stop.get();
                }
            }

            LOGGER.error(
                    "{} couldn't be resolved with any of the vehicle modes: {} (Digiroad vehicle modes: {}, network "
                            + "vehicle modes: {})",
                    context,
                    vehicleModes,
                    digiroadVehicleModes,
                    networkVehicleModes);
        }

        if (!digiroadStopFound) {
            final Optional<Jore4ScheduledStopPoint> jore4Stop = resolveWithoutDigiroad(importerStop);
            if (jore4Stop.isPresent()) {
                LOGGER.info("Created scheduled stop point: {}", jore4Stop.get());
                return jore4Stop.get();
            }
        }

        LOGGER.error(
                "Stop point with short ID: {} isn't processed any further, no digiroad stop was found or resolved "
                        + "with national ids: {}, network vehicle modes: {}",
                importerStop.shortId().get(),
                elyNumbers,
                networkVehicleModes);
        return null;
    }

    /**
     * Returns the vehicle modes which are tried in order when resolving a stop that was found from Digiroad. If the
     * stop is located on Jore 3 infrastructure links, only the vehicle modes of those networks are allowed, and the
     * modes also listed by Digiroad are tried first. Otherwise, the Digiroad vehicle modes are used as such.
     */
    static List<VehicleMode> candidateVehicleModes(
            final List<VehicleMode> networkVehicleModes, final List<VehicleMode> digiroadVehicleModes) {
        if (networkVehicleModes.isEmpty()) {
            return digiroadVehicleModes;
        }

        final List<VehicleMode> result = new ArrayList<>();
        digiroadVehicleModes.stream().filter(networkVehicleModes::contains).forEach(result::add);
        networkVehicleModes.stream().filter(mode -> !result.contains(mode)).forEach(result::add);
        return result;
    }

    /**
     * Resolves a stop which wasn't found from Digiroad by binding it to the closest Jore 4 infrastructure link of one
     * of the (non-bus) vehicle modes of the Jore 3 networks the stop is located on.
     */
    private Optional<Jore4ScheduledStopPoint> resolveWithoutDigiroad(final ImporterScheduledStopPoint importerStop) {
        final List<VehicleMode> vehicleModes = importerStop.networkVehicleModes().stream()
                .filter(vehicleMode -> vehicleMode != VehicleMode.BUS)
                .toList();
        if (vehicleModes.isEmpty()) {
            return Optional.empty();
        }

        final String context = String.format(
                "Stop point with short ID: %s (not found from Digiroad)",
                importerStop.shortId().get());

        if (importerStop.representativeExternalId().isEmpty()) {
            LOGGER.error("{} doesn't have an external id", context);
            return Optional.empty();
        }

        final ExternalId externalId = importerStop.representativeExternalId().get();
        for (final VehicleMode vehicleMode : vehicleModes) {
            final Optional<Jore4ScheduledStopPoint> jore4Stop =
                    resolveForMode(importerStop, externalId, Optional.empty(), vehicleMode, context);
            if (jore4Stop.isPresent()) {
                return jore4Stop;
            }
        }

        LOGGER.error("{} couldn't be resolved with any of the network vehicle modes: {}", context, vehicleModes);
        return Optional.empty();
    }

    private Optional<Jore4ScheduledStopPoint> resolveForMode(
            final ImporterScheduledStopPoint importerStop,
            final ExternalId externalId,
            final Optional<DigiroadStop> digiroadStop,
            final VehicleMode vehicleMode,
            final String context) {
        final Optional<String> vehicleSubmode = vehicleMode.vehicleSubmode();
        if (vehicleSubmode.isEmpty() || vehicleSubmode.get().isBlank()) {
            LOGGER.error("{}: vehicle mode {} is not supported", context, vehicleMode);
            return Optional.empty();
        }

        return switch (vehicleMode) {
            case BUS ->
                digiroadStop.flatMap(stop -> resolveBus(importerStop, externalId, stop, vehicleSubmode.get(), context));
            case TRAM, METRO, TRAIN, FERRY ->
                resolveByClosestLink(importerStop, externalId, vehicleMode, vehicleSubmode.get(), context);
            default -> Optional.empty();
        };
    }

    private Optional<Jore4ScheduledStopPoint> resolveBus(
            final ImporterScheduledStopPoint importerStop,
            final ExternalId externalId,
            final DigiroadStop digiroadStop,
            final String vehicleSubmode,
            final String context) {
        if (digiroadStop.digiroadLinkId().isBlank()) {
            LOGGER.error("{} doesn't have a digiroad link id, vehicle mode {}", context, VehicleMode.BUS);
            return Optional.empty();
        }

        final Optional<UUID> linkId =
                infrastructureNetworkRepository.findLinkIdByExternalId(digiroadStop.digiroadLinkId(), vehicleSubmode);
        if (linkId.isEmpty()) {
            LOGGER.error(
                    "{}: no {} infrastructure link found with external id {}, vehicle mode {}",
                    context,
                    vehicleSubmode,
                    digiroadStop.digiroadLinkId(),
                    VehicleMode.BUS);
            return Optional.empty();
        }

        return Optional.of(createStop(
                importerStop,
                externalId,
                linkId.get(),
                digiroadStop.digiroadLinkId(),
                Jore4ScheduledStopPointDirection.valueOf(
                        digiroadStop.directionOnInfraLink().name()),
                VehicleMode.BUS));
    }

    private Optional<Jore4ScheduledStopPoint> resolveByClosestLink(
            final ImporterScheduledStopPoint importerStop,
            final ExternalId externalId,
            final VehicleMode vehicleMode,
            final String vehicleSubmode,
            final String context) {
        final Optional<Jore4ClosestInfrastructureLink> closestLink =
                infrastructureNetworkRepository.findClosestLink(importerStop.location(), vehicleSubmode);
        if (closestLink.isEmpty()) {
            LOGGER.error(
                    "{}: no {} infrastructure link found within {} m, vehicle mode {}",
                    context,
                    vehicleSubmode,
                    IJore4InfrastructureNetworkRepository.SEARCH_RADIUS_METERS,
                    vehicleMode);
            return Optional.empty();
        }

        final Jore4ClosestInfrastructureLink link = closestLink.get();
        LOGGER.debug(
                "{}: closest {} link {} (external id {}) is {} m away",
                context,
                vehicleSubmode,
                link.infrastructureLinkId(),
                link.externalLinkId(),
                link.distanceInMeters());

        Optional<Jore4ScheduledStopPointDirection> direction = infrastructureNetworkRepository.findPointDirectionOnLink(
                importerStop.location(), link.infrastructureLinkId());
        if (direction.isEmpty()) {
            direction = link.oneWayDirection();
            direction.ifPresent(oneWayDirection -> LOGGER.info(
                    "{}: direction on {} link {} couldn't be resolved from the location, using the one-way direction "
                            + "of the link: {}",
                    context,
                    vehicleSubmode,
                    link.infrastructureLinkId(),
                    oneWayDirection));
        }

        if (direction.isEmpty()) {
            LOGGER.error(
                    "{}: direction on bidirectional {} link {} (external id {}, {} m away) couldn't be resolved, "
                            + "vehicle mode {}",
                    context,
                    vehicleSubmode,
                    link.infrastructureLinkId(),
                    link.externalLinkId(),
                    link.distanceInMeters(),
                    vehicleMode);
            return Optional.empty();
        }

        return Optional.of(createStop(
                importerStop,
                externalId,
                link.infrastructureLinkId(),
                link.externalLinkId(),
                direction.get(),
                vehicleMode));
    }

    private static Jore4ScheduledStopPoint createStop(
            final ImporterScheduledStopPoint importerStop,
            final ExternalId externalId,
            final UUID infrastructureLinkId,
            final String externalInfrastructureLinkId,
            final Jore4ScheduledStopPointDirection direction,
            final VehicleMode vehicleMode) {
        return Jore4ScheduledStopPoint.of(
                UUID.randomUUID(),
                externalId.value(),
                infrastructureLinkId,
                externalInfrastructureLinkId,
                direction,
                vehicleMode,
                importerStop.shortId().get(),
                importerStop.location(),
                importerStop.placeExternalId(),
                DEFAULT_PRIORITY,
                Optional.of(DEFAULT_VALIDITY_START),
                Optional.of(DEFAULT_VALIDITY_END));
    }
}

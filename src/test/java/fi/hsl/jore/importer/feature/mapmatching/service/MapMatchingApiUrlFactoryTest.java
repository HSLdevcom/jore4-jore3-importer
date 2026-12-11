package fi.hsl.jore.importer.feature.mapmatching.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import fi.hsl.jore.importer.feature.jore4.entity.VehicleMode;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;

class MapMatchingApiUrlFactoryTest {

    @Nested
    @DisplayName("Build the URL of the map matching API")
    class BuildMapMatchingApiUrl {

        private static final String EXPECTED_API_URL =
                "https://localhost:3005/api/match/public-transport-route/v1/bus.json";

        @Nested
        @DisplayName("When the base URL doesn't end with slash")
        class WhenBaseUrlDoesNotEndWithSlash {

            private static final String API_BASE_URL = "https://localhost:3005";

            @Test
            @DisplayName("Should return the full URL of the map matching API")
            void shouldReturnFullUrlOfMapMatchingAPI() {
                final String actualUrl = MapMatchingApiUrlFactory.buildMapMatchingApiUrl(API_BASE_URL, VehicleMode.BUS);
                assertThat(actualUrl).isEqualTo(EXPECTED_API_URL);
            }
        }

        @Nested
        @DisplayName("When the base URL ends with slash")
        class WhenBaseUrlEndsWithSlash {

            private static final String API_BASE_URL = "https://localhost:3005/";

            @Test
            @DisplayName("Should return the full URL of the map matching API")
            void shouldReturnFullUrlOfMapMatchingAPI() {
                final String actualUrl = MapMatchingApiUrlFactory.buildMapMatchingApiUrl(API_BASE_URL, VehicleMode.BUS);
                assertThat(actualUrl).isEqualTo(EXPECTED_API_URL);
            }
        }

        @ParameterizedTest
        @EnumSource(value = VehicleMode.class, names = "UNKNOWN", mode = EnumSource.Mode.EXCLUDE)
        @DisplayName("Should use the map matching profile of the vehicle mode")
        void shouldUseMapMatchingProfileOfVehicleMode(final VehicleMode vehicleMode) {
            final String actualUrl =
                    MapMatchingApiUrlFactory.buildMapMatchingApiUrl("https://localhost:3005", vehicleMode);
            assertThat(actualUrl)
                    .isEqualTo("https://localhost:3005/api/match/public-transport-route/v1/" + vehicleMode.getValue()
                            + ".json");
        }

        @Test
        @DisplayName("Should throw an exception when the vehicle mode is unknown")
        void shouldThrowExceptionWhenVehicleModeIsUnknown() {
            assertThatThrownBy(() -> MapMatchingApiUrlFactory.buildMapMatchingApiUrl(
                            "https://localhost:3005", VehicleMode.UNKNOWN))
                    .isInstanceOf(IllegalArgumentException.class);
        }
    }
}

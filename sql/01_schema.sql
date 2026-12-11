-- =====================================================================
-- Flight Delays & Weather - relational schema (MySQL 8.0, InnoDB)
-- DSCI 551 Fall 2026 course project
--
-- Nine tables. `flight` is the fact table (one row per scheduled BTS
-- flight, ~7.0M rows); everything else is a dimension or a 1:0..1 detail.
--
-- This file creates tables with PRIMARY KEYs, UNIQUE keys and CHECKs only.
-- Secondary indexes (02_indexes.sql) and FOREIGN KEYs (03_foreign_keys.sql)
-- are added after the bulk load: building a B+ tree once from sorted input
-- is much cheaper than maintaining it row by row during 7M inserts.
-- =====================================================================

CREATE DATABASE IF NOT EXISTS flightwx
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE flightwx;

-- ---------------------------------------------------------------------
-- Reporting airlines (14 in Aug 2025 - Jul 2026).
-- ---------------------------------------------------------------------
CREATE TABLE carrier (
  carrier_code  CHAR(2) CHARACTER SET ascii NOT NULL,   -- BTS/IATA code, e.g. 'WN'
  carrier_name  VARCHAR(60)  NOT NULL,
  carrier_type  ENUM('network','low-cost','regional') NOT NULL,
  dot_id        INT UNSIGNED NOT NULL,                  -- US DOT carrier id
  PRIMARY KEY (carrier_code),
  UNIQUE KEY uq_carrier_dot (dot_id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Airports. The BTS numeric AirportID is the key because it is stable when
-- an IATA code changes (BTS still reports Palm Beach as 'PBI' after the
-- airport's IATA code became 'DJT' in the reference data).
-- ---------------------------------------------------------------------
CREATE TABLE airport (
  airport_id    INT UNSIGNED NOT NULL,                  -- BTS AirportID
  iata_code     CHAR(3) CHARACTER SET ascii NOT NULL,   -- code as reported by BTS
  airport_name  VARCHAR(100) NOT NULL,
  city_name     VARCHAR(60)  NOT NULL,                  -- BTS city, e.g. 'Denver, CO'
  state_code    CHAR(2) CHARACTER SET ascii NOT NULL,   -- 'TT' = Pacific territories
  latitude      DECIMAL(8,6) NOT NULL,
  longitude     DECIMAL(9,6) NOT NULL,
  elevation_ft  SMALLINT NULL,
  tz_name       VARCHAR(40) CHARACTER SET ascii NOT NULL, -- IANA zone, e.g. 'America/Denver'
  PRIMARY KEY (airport_id),
  UNIQUE KEY uq_airport_iata (iata_code),
  CONSTRAINT ck_airport_lat CHECK (latitude BETWEEN -90 AND 90),
  CONSTRAINT ck_airport_lon CHECK (longitude BETWEEN -180 AND 180)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- BTS cancellation codes: A carrier, B weather, C National Air System, D security.
-- ---------------------------------------------------------------------
CREATE TABLE cancellation_reason (
  code         CHAR(1) CHARACTER SET ascii NOT NULL,
  description  VARCHAR(30) NOT NULL,
  PRIMARY KEY (code)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- WMO 4677 present-weather codes used by Open-Meteo's `weather_code`.
-- ---------------------------------------------------------------------
CREATE TABLE weather_code (
  code              TINYINT UNSIGNED NOT NULL,
  description       VARCHAR(40) NOT NULL,
  category          ENUM('clear','cloudy','fog','drizzle','freezing','rain','snow','thunderstorm') NOT NULL,
  is_precipitation  BOOLEAN NOT NULL,
  PRIMARY KEY (code)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- FAA aircraft model reference (ACFTREF), only models flown in the data.
-- ---------------------------------------------------------------------
CREATE TABLE aircraft_model (
  model_code     CHAR(7) CHARACTER SET ascii NOT NULL,  -- FAA MFR MDL CODE
  manufacturer   VARCHAR(40) NOT NULL,
  model          VARCHAR(30) NOT NULL,
  model_family   VARCHAR(40) NOT NULL,                  -- derived, e.g. 'Boeing 737 MAX'
  aircraft_type  CHAR(1) CHARACTER SET ascii NOT NULL,  -- FAA TYPE-ACFT (5 = multi-engine fixed wing)
  engine_type    TINYINT UNSIGNED NULL,                 -- FAA TYPE-ENG (4 turbojet, 5 turbofan)
  num_engines    TINYINT UNSIGNED NULL,
  num_seats      SMALLINT UNSIGNED NULL,
  PRIMARY KEY (model_code)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Every tail number that appears in BTS (FAA match where possible).
-- ---------------------------------------------------------------------
CREATE TABLE aircraft (
  tail_number  VARCHAR(6) CHARACTER SET ascii NOT NULL, -- 'N' + up to 5 characters
  model_code   CHAR(7) CHARACTER SET ascii NULL,        -- NULL when not matched in the FAA registry
  year_mfr     SMALLINT UNSIGNED NULL,
  faa_source   ENUM('MASTER','DEREG','NONE') NOT NULL,  -- which FAA file matched
  PRIMARY KEY (tail_number),
  CONSTRAINT ck_aircraft_year CHECK (year_mfr IS NULL OR year_mfr BETWEEN 1950 AND 2026)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Hourly weather per airport in UTC (Open-Meteo archive, ERA5-based).
-- Clustered on (airport_id, obs_hour_utc): the natural join key from a flight.
-- ---------------------------------------------------------------------
CREATE TABLE weather_hourly (
  airport_id        INT UNSIGNED NOT NULL,
  obs_hour_utc      DATETIME NOT NULL,                  -- start of the hour, UTC
  temperature_c     DECIMAL(4,1) NULL,
  precipitation_mm  DECIMAL(5,2) NULL,                  -- rain + showers + snow water equivalent
  rain_mm           DECIMAL(5,2) NULL,
  snowfall_cm       DECIMAL(5,2) NULL,
  wind_speed_kmh    DECIMAL(5,1) NULL,
  wind_gusts_kmh    DECIMAL(5,1) NULL,
  cloud_cover_pct   TINYINT UNSIGNED NULL,
  weather_code      TINYINT UNSIGNED NULL,              -- WMO code
  PRIMARY KEY (airport_id, obs_hour_utc)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Flights (fact table). flight_id is assigned in date order by the loader,
-- so the clustered B+ tree (PRIMARY KEY) is physically ordered by date.
-- Two STORED generated columns derive join/grouping keys from stored data:
--   dep_hour_utc   - scheduled departure truncated to the hour (weather join key)
--   sched_dep_hour - local scheduled departure hour 0-23 (busy-hours query)
-- ---------------------------------------------------------------------
CREATE TABLE flight (
  flight_id          INT UNSIGNED NOT NULL,
  flight_date        DATE NOT NULL,                     -- local date of scheduled departure
  carrier_code       CHAR(2) CHARACTER SET ascii NOT NULL,
  flight_number      SMALLINT UNSIGNED NOT NULL,
  tail_number        VARCHAR(6) CHARACTER SET ascii NULL,
  origin_id          INT UNSIGNED NOT NULL,
  dest_id            INT UNSIGNED NOT NULL,
  crs_dep_time       TIME NOT NULL,                     -- scheduled departure, origin local time
  sched_dep_utc      DATETIME NOT NULL,                 -- scheduled departure, UTC
  crs_arr_time       TIME NOT NULL,                     -- scheduled arrival, destination local time
  dep_delay          SMALLINT NULL,                     -- minutes, negative = early
  arr_delay          SMALLINT NULL,
  taxi_out           SMALLINT UNSIGNED NULL,
  taxi_in            SMALLINT UNSIGNED NULL,
  crs_elapsed        SMALLINT NULL,                     -- BTS has a few negative values
  actual_elapsed     SMALLINT UNSIGNED NULL,
  air_time           SMALLINT UNSIGNED NULL,
  distance           SMALLINT UNSIGNED NOT NULL,        -- miles
  cancelled          BOOLEAN NOT NULL,
  cancellation_code  CHAR(1) CHARACTER SET ascii NULL,
  diverted           BOOLEAN NOT NULL,
  dep_hour_utc       DATETIME
                     AS (sched_dep_utc - INTERVAL MINUTE(sched_dep_utc) MINUTE) STORED NOT NULL,
  sched_dep_hour     TINYINT UNSIGNED AS (HOUR(crs_dep_time)) STORED NOT NULL,
  PRIMARY KEY (flight_id),
  CONSTRAINT ck_flight_cancel_code CHECK ((cancelled = 1) = (cancellation_code IS NOT NULL)),
  CONSTRAINT ck_flight_dep_delay   CHECK (cancelled = 1 OR dep_delay IS NOT NULL),
  CONSTRAINT ck_flight_arr_delay   CHECK (cancelled = 1 OR diverted = 1 OR arr_delay IS NOT NULL),
  CONSTRAINT ck_flight_flags       CHECK (cancelled IN (0,1) AND diverted IN (0,1))
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Delay-cause minutes. BTS fills these only when a flight arrives 15+ min
-- late (~22% of flights), so they live in a 1:0..1 table instead of five
-- mostly-NULL columns on the 7M-row fact table.
-- ---------------------------------------------------------------------
CREATE TABLE flight_delay_cause (
  flight_id            INT UNSIGNED NOT NULL,
  carrier_delay        SMALLINT UNSIGNED NOT NULL,
  weather_delay        SMALLINT UNSIGNED NOT NULL,
  nas_delay            SMALLINT UNSIGNED NOT NULL,
  security_delay       SMALLINT UNSIGNED NOT NULL,
  late_aircraft_delay  SMALLINT UNSIGNED NOT NULL,
  PRIMARY KEY (flight_id)
) ENGINE=InnoDB;

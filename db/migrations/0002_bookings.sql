-- 0002_bookings.sql
-- Owner: Person 5 (persistence).
--
-- Booking attempts are per itinerary version and per item. The unique
-- idempotency_key makes retries safe: the same trip/version/item can only
-- produce one booking row.

create table bookings (
  booking_id        uuid primary key,
  trip_id           uuid not null references trips(trip_id) on delete cascade,
  user_id           text not null check (length(user_id) between 1 and 128),
  itinerary_version integer not null,
  item_id           text not null check (length(item_id) > 0),
  item_kind         text not null check (item_kind in (
                      'transport', 'lodging', 'activity', 'meal', 'free_time', 'checkout')),
  status            text not null check (status in (
                      'pending', 'confirmed', 'failed', 'partially_booked')),
  confirmation_id   text,
  provider          text not null default 'mock',
  amount            numeric(12,2) check (amount is null or amount >= 0),
  currency          char(3),
  idempotency_key   text not null unique,
  error             text,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now(),
  foreign key (trip_id, itinerary_version)
    references itinerary_versions (trip_id, version) on delete cascade
);

create index bookings_trip_created_idx on bookings (trip_id, created_at);
create index bookings_user_created_idx on bookings (user_id, created_at desc);

create trigger bookings_set_updated_at before update on bookings
  for each row execute function set_updated_at();

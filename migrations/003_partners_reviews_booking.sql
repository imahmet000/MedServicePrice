-- Practice 11: partner clinics (B2B), doctors, ratings/reviews and online booking through the aggregator.
ALTER TABLE clinics ADD COLUMN is_partner BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE clinics ADD COLUMN partner_since TIMESTAMPTZ;
ALTER TABLE clinics ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE clinics ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE clinics ADD COLUMN working_hours TEXT NOT NULL DEFAULT '';

-- A partner account belongs to exactly one clinic and manages only that clinic.
ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'patient' CHECK (role IN ('patient','partner'));
ALTER TABLE users ADD COLUMN clinic_id BIGINT REFERENCES clinics(id) ON DELETE SET NULL;
ALTER TABLE users ADD CONSTRAINT partner_has_clinic CHECK (role = 'patient' OR clinic_id IS NOT NULL);

CREATE TABLE doctors (
    id BIGSERIAL PRIMARY KEY,
    clinic_id BIGINT NOT NULL REFERENCES clinics(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL,
    specialty TEXT NOT NULL,
    experience_years INTEGER NOT NULL DEFAULT 0 CHECK (experience_years BETWEEN 0 AND 70),
    bio TEXT NOT NULL DEFAULT '',
    active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX doctors_clinic_idx ON doctors (clinic_id, active);

-- doctor_id NULL = a review of the clinic itself, otherwise of that doctor. One review per user and target.
CREATE TABLE reviews (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    clinic_id BIGINT NOT NULL REFERENCES clinics(id) ON DELETE CASCADE,
    doctor_id BIGINT REFERENCES doctors(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment TEXT NOT NULL DEFAULT '' CHECK (char_length(comment) <= 800),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX reviews_one_per_target ON reviews (user_id, clinic_id, (COALESCE(doctor_id, 0)));
CREATE INDEX reviews_clinic_idx ON reviews (clinic_id, created_at DESC);

CREATE TABLE slots (
    id BIGSERIAL PRIMARY KEY,
    doctor_id BIGINT NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
    starts_at TIMESTAMPTZ NOT NULL,
    duration_min INTEGER NOT NULL DEFAULT 30 CHECK (duration_min BETWEEN 10 AND 240),
    booked BOOLEAN NOT NULL DEFAULT false,
    UNIQUE (doctor_id, starts_at)
);
CREATE INDEX slots_free_idx ON slots (doctor_id, starts_at) WHERE NOT booked;

CREATE TABLE appointments (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    clinic_id BIGINT NOT NULL REFERENCES clinics(id) ON DELETE CASCADE,
    doctor_id BIGINT NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
    slot_id BIGINT NOT NULL REFERENCES slots(id) ON DELETE CASCADE,
    service TEXT NOT NULL DEFAULT '',
    patient_name TEXT NOT NULL,
    patient_phone TEXT NOT NULL,
    comment TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','confirmed','cancelled','completed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- a slot can hold only one live appointment; a cancelled one frees it
CREATE UNIQUE INDEX appointments_live_slot ON appointments (slot_id) WHERE status IN ('pending','confirmed');
CREATE INDEX appointments_user_idx ON appointments (user_id, created_at DESC);
CREATE INDEX appointments_clinic_idx ON appointments (clinic_id, created_at DESC);

CREATE TABLE partner_applications (
    id BIGSERIAL PRIMARY KEY,
    clinic_name TEXT NOT NULL,
    city TEXT NOT NULL,
    contact_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','approved','rejected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

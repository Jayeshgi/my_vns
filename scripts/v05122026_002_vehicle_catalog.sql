ALTER TABLE public.vehicles
    ALTER COLUMN brand_name TYPE VARCHAR(80) USING brand_name::text,
    ALTER COLUMN model_name TYPE VARCHAR(80) USING model_name::text,
    ADD COLUMN catalog_source VARCHAR(10) NOT NULL DEFAULT 'legacy'
        CHECK (catalog_source IN ('legacy','catalog','custom'));
ALTER TABLE public.vehicles ALTER COLUMN catalog_source SET DEFAULT 'custom';

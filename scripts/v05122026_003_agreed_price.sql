ALTER TABLE public.subscriptions ADD COLUMN agreed_price NUMERIC(10,2) CHECK (agreed_price >= 0);

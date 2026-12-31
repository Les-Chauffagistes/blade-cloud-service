-- CreateTable
CREATE TABLE "relays" (
    "user_id" TEXT NOT NULL,
    "relay_id" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "publish_interval_seconds" INTEGER NOT NULL,
    "miners" JSONB NOT NULL,
    "received_at" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "relays_pkey" PRIMARY KEY ("user_id","relay_id")
);

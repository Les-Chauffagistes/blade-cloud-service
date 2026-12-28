-- CreateTable
CREATE TABLE "relay_routes" (
    "user_id" TEXT NOT NULL,
    "relay_id" TEXT NOT NULL,
    "mac" TEXT NOT NULL,
    "key_hash" TEXT NOT NULL,
    "key" TEXT NOT NULL,
    "status" INTEGER NOT NULL,
    "body" BYTEA NOT NULL,
    "received_at" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "relay_routes_pkey" PRIMARY KEY ("user_id","relay_id","mac","key_hash")
);

-- CreateIndex
CREATE INDEX "relay_routes_user_id_mac_idx" ON "relay_routes"("user_id", "mac");

-- AddForeignKey
ALTER TABLE "relay_routes" ADD CONSTRAINT "relay_routes_user_id_relay_id_fkey" FOREIGN KEY ("user_id", "relay_id") REFERENCES "relays"("user_id", "relay_id") ON DELETE CASCADE ON UPDATE CASCADE;


-- Video Streaming Microservices Architecture
-- PostgreSQL 16. One schema per bounded context; no foreign key crosses a context.

CREATE SCHEMA IF NOT EXISTS "identity";
CREATE SCHEMA IF NOT EXISTS "users_channels";
CREATE SCHEMA IF NOT EXISTS "video_catalog";
CREATE SCHEMA IF NOT EXISTS "moderation";
CREATE SCHEMA IF NOT EXISTS "viewing";
CREATE SCHEMA IF NOT EXISTS "access_plans";
CREATE SCHEMA IF NOT EXISTS "community";

-- Identity
CREATE TABLE "identity"."accounts" (
  "id" uuid NOT NULL,
  "email" varchar(255) NOT NULL UNIQUE,
  "password_hash" varchar(255) NULL,
  "status" varchar(255) NOT NULL CHECK ("status" IN ('active', 'locked', 'deleted')),
  "created_at" timestamptz NOT NULL,
  PRIMARY KEY ("id")
);

-- Identity
CREATE TABLE "identity"."sessions" (
  "id" uuid NOT NULL,
  "account_id" uuid NOT NULL,
  "refresh_token_hash" varchar(255) NOT NULL UNIQUE,
  "expires_at" timestamptz NOT NULL,
  "revoked_at" timestamptz NULL,
  PRIMARY KEY ("id"),
  FOREIGN KEY ("account_id") REFERENCES "identity"."accounts" ("id")
);
CREATE INDEX "ix_sessions_account_id" ON "identity"."sessions" ("account_id");

-- Users & Channels
-- account_id refers to accounts, owned by another context (no foreign key).
CREATE TABLE "users_channels"."users" (
  "id" uuid NOT NULL,
  "account_id" uuid NOT NULL UNIQUE,
  "display_name" varchar(255) NOT NULL,
  "country" varchar(255) NULL,
  "restricted_mode" boolean NOT NULL,
  "created_at" timestamptz NOT NULL,
  PRIMARY KEY ("id")
);

-- Users & Channels
CREATE TABLE "users_channels"."channels" (
  "id" uuid NOT NULL,
  "owner_user_id" uuid NOT NULL,
  "handle" varchar(255) NOT NULL UNIQUE,
  "title" varchar(255) NOT NULL,
  "description" text NULL,
  "created_at" timestamptz NOT NULL,
  PRIMARY KEY ("id"),
  FOREIGN KEY ("owner_user_id") REFERENCES "users_channels"."users" ("id")
);
CREATE INDEX "ix_channels_owner_user_id" ON "users_channels"."channels" ("owner_user_id");

-- Users & Channels
CREATE TABLE "users_channels"."channel_subscriptions" (
  "user_id" uuid NOT NULL,
  "channel_id" uuid NOT NULL,
  "notify" varchar(255) NOT NULL CHECK ("notify" IN ('all', 'personalised', 'none')),
  "created_at" timestamptz NOT NULL,
  PRIMARY KEY ("user_id", "channel_id"),
  FOREIGN KEY ("user_id") REFERENCES "users_channels"."users" ("id"),
  FOREIGN KEY ("channel_id") REFERENCES "users_channels"."channels" ("id")
);
CREATE INDEX "ix_channel_subscriptions_channel_id" ON "users_channels"."channel_subscriptions" ("channel_id");

-- Video Catalog
-- channel_id refers to channels, owned by another context (no foreign key).
CREATE TABLE "video_catalog"."videos" (
  "id" uuid NOT NULL,
  "channel_id" uuid NOT NULL,
  "title" varchar(255) NOT NULL,
  "description" text NULL,
  "visibility" varchar(255) NOT NULL CHECK ("visibility" IN ('public', 'unlisted', 'private')),
  "status" varchar(255) NOT NULL CHECK ("status" IN ('uploading', 'review', 'processing', 'published', 'rejected')),
  "duration_s" integer NULL,
  "published_at" timestamptz NULL,
  "created_at" timestamptz NOT NULL,
  PRIMARY KEY ("id")
);
CREATE INDEX "ix_videos_channel_id" ON "video_catalog"."videos" ("channel_id");
CREATE INDEX "ix_videos_status" ON "video_catalog"."videos" ("status");

-- Video Catalog
CREATE TABLE "video_catalog"."upload_sessions" (
  "id" uuid NOT NULL,
  "video_id" uuid NOT NULL,
  "object_key" varchar(255) NOT NULL UNIQUE,
  "size_bytes" bigint NOT NULL,
  "checksum_sha256" varchar(255) NOT NULL,
  "idempotency_key" varchar(255) NOT NULL UNIQUE,
  "expires_at" timestamptz NOT NULL,
  PRIMARY KEY ("id"),
  FOREIGN KEY ("video_id") REFERENCES "video_catalog"."videos" ("id")
);
CREATE INDEX "ix_upload_sessions_video_id" ON "video_catalog"."upload_sessions" ("video_id");

-- Video Catalog
CREATE TABLE "video_catalog"."video_renditions" (
  "video_id" uuid NOT NULL,
  "profile" varchar(255) NOT NULL,
  "codec" varchar(255) NOT NULL,
  "bitrate_kbps" integer NOT NULL,
  "manifest_key" varchar(255) NOT NULL,
  PRIMARY KEY ("video_id", "profile"),
  FOREIGN KEY ("video_id") REFERENCES "video_catalog"."videos" ("id")
);

-- Moderation
-- video_id refers to videos, owned by another context (no foreign key).
CREATE TABLE "moderation"."moderation_decisions" (
  "id" uuid NOT NULL,
  "video_id" uuid NOT NULL,
  "decision" varchar(255) NOT NULL CHECK ("decision" IN ('approved', 'rejected', 'escalated')),
  "policy_code" varchar(255) NULL,
  "reviewer" varchar(255) NOT NULL,
  "decided_at" timestamptz NOT NULL,
  PRIMARY KEY ("id")
);
CREATE INDEX "ix_moderation_decisions_video_id" ON "moderation"."moderation_decisions" ("video_id");

-- Viewing
-- user_id refers to users, owned by another context (no foreign key).
-- video_id refers to videos, owned by another context (no foreign key).
CREATE TABLE "viewing"."watch_history" (
  "user_id" uuid NOT NULL,
  "video_id" uuid NOT NULL,
  "position_s" integer NOT NULL,
  "completed" boolean NOT NULL,
  "updated_at" timestamptz NOT NULL,
  PRIMARY KEY ("user_id", "video_id")
);
CREATE INDEX "ix_watch_history_updated_at" ON "viewing"."watch_history" ("updated_at");

-- Access & Plans
CREATE TABLE "access_plans"."plans" (
  "id" uuid NOT NULL,
  "code" varchar(255) NOT NULL UNIQUE,
  "name" varchar(255) NOT NULL,
  "price" numeric(18,2) NOT NULL,
  "currency" varchar(255) NOT NULL,
  PRIMARY KEY ("id")
);

-- Access & Plans
-- user_id refers to users, owned by another context (no foreign key).
CREATE TABLE "access_plans"."entitlements" (
  "id" uuid NOT NULL,
  "user_id" uuid NOT NULL,
  "plan_id" uuid NOT NULL,
  "valid_from" timestamptz NOT NULL,
  "valid_to" timestamptz NULL,
  PRIMARY KEY ("id"),
  FOREIGN KEY ("plan_id") REFERENCES "access_plans"."plans" ("id")
);
CREATE INDEX "ix_entitlements_user_id" ON "access_plans"."entitlements" ("user_id");
CREATE INDEX "ix_entitlements_plan_id" ON "access_plans"."entitlements" ("plan_id");

-- Access & Plans
-- video_id refers to videos, owned by another context (no foreign key).
CREATE TABLE "access_plans"."video_access_rules" (
  "video_id" uuid NOT NULL,
  "country" varchar(255) NOT NULL,
  "rule" varchar(255) NOT NULL CHECK ("rule" IN ('allow', 'deny', 'age_gate')),
  PRIMARY KEY ("video_id", "country")
);

-- Community
-- video_id refers to videos, owned by another context (no foreign key).
-- author_user_id refers to users, owned by another context (no foreign key).
CREATE TABLE "community"."comments" (
  "id" uuid NOT NULL,
  "video_id" uuid NOT NULL,
  "author_user_id" uuid NOT NULL,
  "parent_comment_id" uuid NULL,
  "body" text NOT NULL,
  "status" varchar(255) NOT NULL CHECK ("status" IN ('visible', 'held', 'removed')),
  "created_at" timestamptz NOT NULL,
  PRIMARY KEY ("id"),
  FOREIGN KEY ("parent_comment_id") REFERENCES "community"."comments" ("id")
);
CREATE INDEX "ix_comments_video_id" ON "community"."comments" ("video_id");
CREATE INDEX "ix_comments_author_user_id" ON "community"."comments" ("author_user_id");
CREATE INDEX "ix_comments_parent_comment_id" ON "community"."comments" ("parent_comment_id");
CREATE INDEX "ix_comments_created_at" ON "community"."comments" ("created_at");

-- Community
-- user_id refers to users, owned by another context (no foreign key).
-- video_id refers to videos, owned by another context (no foreign key).
CREATE TABLE "community"."reactions" (
  "user_id" uuid NOT NULL,
  "video_id" uuid NOT NULL,
  "kind" varchar(255) NOT NULL CHECK ("kind" IN ('like', 'dislike')),
  "created_at" timestamptz NOT NULL,
  PRIMARY KEY ("user_id", "video_id")
);
CREATE INDEX "ix_reactions_video_id" ON "community"."reactions" ("video_id");

-- Moderation
CREATE TABLE "moderation"."moderation_outbox" (
  "id" uuid NOT NULL,
  "aggregate_id" uuid NOT NULL,
  "event_type" varchar(255) NOT NULL,
  "payload" jsonb NOT NULL,
  "created_at" timestamptz NOT NULL,
  "published_at" timestamptz NULL,
  PRIMARY KEY ("id")
);
CREATE INDEX "ix_moderation_outbox_aggregate_id" ON "moderation"."moderation_outbox" ("aggregate_id");
CREATE INDEX "ix_moderation_outbox_published_at" ON "moderation"."moderation_outbox" ("published_at");

-- Community
CREATE TABLE "community"."community_outbox" (
  "id" uuid NOT NULL,
  "aggregate_id" uuid NOT NULL,
  "event_type" varchar(255) NOT NULL,
  "payload" jsonb NOT NULL,
  "created_at" timestamptz NOT NULL,
  "published_at" timestamptz NULL,
  PRIMARY KEY ("id")
);
CREATE INDEX "ix_community_outbox_aggregate_id" ON "community"."community_outbox" ("aggregate_id");
CREATE INDEX "ix_community_outbox_published_at" ON "community"."community_outbox" ("published_at");

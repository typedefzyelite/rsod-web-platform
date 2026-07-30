-- 扩展检测记录表，支持语义分割结果（class_stats 等）
-- 在 init_db.sql 执行之后运行

ALTER TABLE users ADD COLUMN IF NOT EXISTS bio TEXT;

ALTER TABLE detection_records
    ADD COLUMN IF NOT EXISTS filename VARCHAR(255),
    ADD COLUMN IF NOT EXISTS image_url VARCHAR(500),
    ADD COLUMN IF NOT EXISTS result_image_url VARCHAR(500),
    ADD COLUMN IF NOT EXISTS mask_image_url VARCHAR(500),
    ADD COLUMN IF NOT EXISTS class_stats JSONB,
    ADD COLUMN IF NOT EXISTS top_class_name VARCHAR(100),
    ADD COLUMN IF NOT EXISTS top_class_name_cn VARCHAR(100),
    ADD COLUMN IF NOT EXISTS top_class_ratio DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS original_image_key VARCHAR(500),
    ADD COLUMN IF NOT EXISTS result_image_key VARCHAR(500),
    ADD COLUMN IF NOT EXISTS mask_image_key VARCHAR(500),
    ADD COLUMN IF NOT EXISTS analysis_profile JSONB;

CREATE INDEX IF NOT EXISTS idx_detection_records_type ON detection_records(type);

-- API 密钥（个人中心）
CREATE TABLE IF NOT EXISTS api_keys (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,
    key_hash VARCHAR(255) NOT NULL,
    key_prefix VARCHAR(20) NOT NULL,
    active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_api_keys_user_id ON api_keys(user_id);

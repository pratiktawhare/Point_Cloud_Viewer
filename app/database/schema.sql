-- Local SQLite schema for 3D Point Cloud Viewer
-- Automatically applied on first run via app/database/repository.py.

CREATE TABLE IF NOT EXISTS uploads (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name        TEXT    NOT NULL,
    file_format      TEXT    NOT NULL CHECK (file_format IN ('PLY', 'LAS', 'LAZ', 'PCD')),
    file_size_bytes  INTEGER NOT NULL CHECK (file_size_bytes >= 0),
    uploaded_at      TEXT    NOT NULL, -- ISO 8601 timestamp with timezone offset
    total_points     INTEGER NOT NULL CHECK (total_points >= 0),
    x_min            REAL    NOT NULL,
    x_max            REAL    NOT NULL,
    y_min            REAL    NOT NULL,
    y_max            REAL    NOT NULL,
    z_min            REAL    NOT NULL,
    z_max            REAL    NOT NULL,
    bbox_length      REAL    NOT NULL CHECK (bbox_length >= 0),
    bbox_width       REAL    NOT NULL CHECK (bbox_width >= 0),
    bbox_height      REAL    NOT NULL CHECK (bbox_height >= 0),
    has_rgb          INTEGER NOT NULL CHECK (has_rgb IN (0, 1)),
    rendering_status TEXT    NOT NULL,
    saved_at         TEXT    NOT NULL  -- ISO 8601 timestamp with timezone offset
);

CREATE INDEX IF NOT EXISTS idx_uploads_saved_at ON uploads (saved_at DESC);
CREATE INDEX IF NOT EXISTS idx_uploads_file_name ON uploads (file_name);


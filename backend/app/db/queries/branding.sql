-- The look of a company's workspace (core.tenant_branding). Row-level security picks the company.

-- name: get_branding
SELECT b.primary_colour, b.secondary_colour, b.accent_colour, b.font, b.logo_file_id, b.icon_file_id, b.row_version, b.updated_at,
       u.full_name AS updated_by_name
  FROM core.tenant_branding b JOIN core.app_user u ON u.id = b.updated_by

-- name: create_branding
INSERT INTO core.tenant_branding (primary_colour, secondary_colour, accent_colour, font, logo_file_id, icon_file_id)
VALUES (:primary_colour, :secondary_colour, :accent_colour, :font, :logo_file_id, :icon_file_id)
ON CONFLICT (tenant_id) DO NOTHING
RETURNING row_version

-- name: update_branding
UPDATE core.tenant_branding
   SET primary_colour = :primary_colour, secondary_colour = :secondary_colour, accent_colour = :accent_colour, font = :font,
       logo_file_id = :logo_file_id, icon_file_id = :icon_file_id
 WHERE row_version = :row_version
RETURNING row_version

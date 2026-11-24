// Dựng giao diện để đặt trên một VPS riêng, API vẫn ở máy chủ văn phòng (19/11/2026).
//
//   HDS_API=https://<tên miền máy chủ AI> npm run build:vps
//
// Ra thư mục dist-vps/: chép nguyên nội dung lên thư mục gốc của site trên VPS.
// Máy chủ văn phòng KHÔNG đổi gì ngoài CORS_ORIGINS trong hds-ai/.env (thêm tên
// miền của VPS) — bản giao diện cũ ở máy chủ vẫn chạy song song như trước.
import { build } from 'vite';
import { existsSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const goc = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ra = path.join(goc, 'dist-vps');

const may = String(process.env.HDS_API || '').trim().replace(/\/+$/, '').replace(/\/api$/i, '');
if (!/^https:\/\/[^/\s]+$/i.test(may)) {
  console.error('Thiếu HDS_API hoặc sai dạng. Ví dụ: HDS_API=https://app.hdslaw.vn npm run build:vps');
  console.error('Phải là https (trang trên VPS chạy https, gọi http sẽ bị trình duyệt chặn).');
  process.exit(1);
}

// Biến có sẵn trong môi trường thắng .env.production: bản này gọi API tuyệt đối.
process.env.VITE_API_BASE_URL = `${may}/api`;
process.env.VITE_BUILD_ID ||= `vps-${new Date().toISOString().slice(0, 16).replace(/[-:T]/g, '')}`;

await build({ root: goc, mode: 'production', build: { outDir: ra, emptyOutDir: true } });

// Khung chat nhúng (embed/) gọi /api cùng origin với chính nó → chỉ chạy được khi
// tải từ máy chủ AI. Để lại trên VPS là có một bản hỏng ai cũng mở được.
const embed = path.join(ra, 'embed');
if (existsSync(embed)) rmSync(embed, { recursive: true, force: true });

// VPS chạy Apache (aaPanel): định tuyến SPA + cache giống khối nginx ở máy chủ.
writeFileSync(path.join(ra, '.htaccess'), `# Sinh bởi scripts/build-vps.mjs — không sửa tay.
Options -Indexes
DirectoryIndex index.html
<IfModule mod_headers.c>
  Header always set X-Content-Type-Options "nosniff"
  Header always set Referrer-Policy "strict-origin-when-cross-origin"
  Header always set X-Frame-Options "SAMEORIGIN"
  <FilesMatch "^index\\.html$">
    Header set Cache-Control "no-cache, must-revalidate"
  </FilesMatch>
  <If "%{REQUEST_URI} =~ m#^/assets/#">
    Header set Cache-Control "public, max-age=31536000, immutable"
  </If>
</IfModule>
<IfModule mod_rewrite.c>
  RewriteEngine On
  RewriteCond %{REQUEST_URI} ^/\\.well-known/ [OR]
  RewriteCond %{REQUEST_FILENAME} -f [OR]
  RewriteCond %{REQUEST_FILENAME} -d
  RewriteRule ^ - [L]
  RewriteRule ^assets/ - [R=404,L]
  RewriteRule ^ index.html [L]
</IfModule>
`);

console.log(`\nXong: ${path.relative(process.cwd(), ra) || ra}`);
console.log(`Giao diện gọi API: ${may}/api`);
console.log('Trên máy chủ văn phòng thêm tên miền VPS vào CORS_ORIGINS (hds-ai/.env) rồi khởi động lại backend.');

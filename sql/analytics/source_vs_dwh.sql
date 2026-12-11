/* =====================================================================
   PHÂN TÍCH – VÌ SAO CẦN KHO DỮ LIỆU? SO SÁNH TRUY VẤN TRÊN NGUỒN VÀ TRÊN KHO
   Câu hỏi: "Mùa 2024, mỗi tay đua có bao nhiêu điểm THẬT (đua chính + Sprint), bao nhiêu trận thắng,
   bao nhiêu pole, cải thiện bao nhiêu bậc so với vị trí xuất phát, điểm và hạng chính thức là bao nhiêu?"
   Chạy từng phần (bôi đen → F5) và xem thẻ Messages để so sánh số lần đọc trang (logical reads) và thời gian.
   ===================================================================== */

/* ---------------------------------------------------------------------
   1A. TRÊN NGUỒN F1_SOURCE: phải tự nối 6 bảng, tự cộng điểm Sprint, tự xử lý dữ liệu cũ nhiều bản ghi,
       tự tìm chặng cuối mùa để lấy điểm chính thức. Mỗi người phân tích viết lại logic này một kiểu.
   --------------------------------------------------------------------- */
USE F1_SOURCE;
SET STATISTICS IO, TIME ON;
WITH diem AS (          -- điểm đua chính + Sprint, số trận thắng, số bậc cải thiện
    SELECT ra.[year] AS Mua, x.driverId,
           SUM(x.points) AS TongDiem, SUM(x.thang) AS SoThang, SUM(x.bac) AS SoBacCaiThien
    FROM (SELECT raceId, driverId, points,
                 CASE WHEN position = 1 THEN 1 ELSE 0 END AS thang,
                 CASE WHEN grid > 0 AND position IS NOT NULL THEN grid - position END AS bac
          FROM dbo.results
          UNION ALL
          SELECT raceId, driverId, points, 0, NULL FROM dbo.sprint_results) x
    JOIN dbo.races ra ON ra.raceId = x.raceId
    GROUP BY ra.[year], x.driverId),
pole AS (               -- pole: phân hạng thứ nhất; chặng không có dữ liệu phân hạng thì lấy xuất phát số 1
    SELECT ra.[year] AS Mua, x.driverId, COUNT(DISTINCT x.raceId) AS SoPole
    FROM (SELECT raceId, driverId FROM dbo.qualifying WHERE position = 1
          UNION
          SELECT r.raceId, r.driverId FROM dbo.results r
          WHERE r.grid = 1 AND NOT EXISTS (SELECT 1 FROM dbo.qualifying q WHERE q.raceId = r.raceId AND q.driverId = r.driverId)) x
    JOIN dbo.races ra ON ra.raceId = x.raceId
    GROUP BY ra.[year], x.driverId),
xh AS (                 -- điểm, hạng chính thức: dòng xếp hạng ở chặng cuối cùng của tay đua trong mùa
    SELECT ra.[year] AS Mua, s.driverId, s.points, s.position,
           ROW_NUMBER() OVER (PARTITION BY ra.[year], s.driverId ORDER BY ra.[round] DESC) AS rn
    FROM dbo.driver_standings s JOIN dbo.races ra ON ra.raceId = s.raceId)
SELECT d.forename + N' ' + d.surname AS TayDua, diem.TongDiem, xh.points AS DiemChinhThuc, xh.position AS Hang,
       diem.SoThang, ISNULL(pole.SoPole, 0) AS SoPole, diem.SoBacCaiThien
FROM diem
JOIN dbo.drivers d ON d.driverId = diem.driverId
LEFT JOIN pole ON pole.Mua = diem.Mua AND pole.driverId = diem.driverId
LEFT JOIN xh   ON xh.Mua   = diem.Mua AND xh.driverId   = diem.driverId AND xh.rn = 1
WHERE diem.Mua = 2024
ORDER BY xh.position;
SET STATISTICS IO, TIME OFF;
GO

/* ---------------------------------------------------------------------
   1B. TRÊN KHO F1_DWH: cùng câu hỏi chỉ cần đọc bảng tổng hợp FactDriverSeason (đã tính sẵn khi nạp,
       đã đối chiếu với điểm chính thức) và nối 1 bảng chiều.
   --------------------------------------------------------------------- */
USE F1_DWH;
SET STATISTICS IO, TIME ON;
SELECT d.FullName AS TayDua, f.TotalPoints AS TongDiem, f.OfficialPoints AS DiemChinhThuc, f.OfficialPosition AS Hang,
       f.Wins AS SoThang, f.Poles AS SoPole, f.PositionsGained AS SoBacCaiThien
FROM FactDriverSeason f
JOIN DimDriver d ON d.DriverKey = f.DriverKey
WHERE f.SeasonKey = 2024
ORDER BY f.OfficialPosition;
SET STATISTICS IO, TIME OFF;
GO

/* ---------------------------------------------------------------------
   2. LỊCH SỬ: nguồn là hệ thống nghiệp vụ, chỉ giữ giá trị HIỆN TẠI (ghi đè);
      kho giữ mọi phiên bản (SCD loại 2) – không thể truy vấn lịch sử này từ nguồn.
      (Chạy sau phần B của sql/tests/demo_incremental_scd.sql)
   --------------------------------------------------------------------- */
SELECT driverId, [number] AS SoXeTrongDanhMuc FROM F1_SOURCE.dbo.drivers WHERE driverId = 830;
SELECT DriverKey, DriverNumber AS SoXeTrongDanhMuc, StartDate, EndDate, IsCurrent FROM F1_DWH.dbo.DimDriver WHERE DriverID = 830;
GO

/* ---------------------------------------------------------------------
   3. CHẤT LƯỢNG DỮ LIỆU: nguồn lưu thời gian dạng chuỗi, tên quốc gia không thống nhất;
      kho đã đổi sang mili-giây và chuẩn hoá một lần trong ETL.
   --------------------------------------------------------------------- */
SELECT TOP 3 q1 AS ThoiGianQ1_Nguon_DangChuoi FROM F1_SOURCE.dbo.qualifying WHERE q1 IS NOT NULL ORDER BY qualifyId DESC;
SELECT TOP 3 Q1Ms AS ThoiGianQ1_Kho_MiliGiay FROM F1_DWH.dbo.FactQualifying WHERE Q1Ms IS NOT NULL ORDER BY QualifyID DESC;
SELECT country AS QuocGia_Nguon, COUNT(*) AS SoTruongDua FROM F1_SOURCE.dbo.circuits WHERE country IN (N'USA', N'United States') GROUP BY country;
SELECT Country AS QuocGia_Kho,   COUNT(*) AS SoTruongDua FROM F1_DWH.dbo.DimCircuit  WHERE Country IN (N'USA', N'United States') GROUP BY Country;

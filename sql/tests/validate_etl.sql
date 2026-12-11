/* =====================================================================
   KIỂM THỬ – KIỂM TRA KHO SAU KHI CHẠY GÓI SSIS 0_Master.dtsx
   ===================================================================== */
USE F1_DWH;
GO
-- 1. Số dòng từng bảng so với số dòng mong đợi (dữ liệu đã CHỌN LỌC 1950–2024; phân hạng từ 2003)
SELECT TenBang, SoDong, SoDongMongDoi,
       CASE WHEN SoDong = SoDongMongDoi THEN N'Đúng' ELSE N'Khác – kiểm tra lại' END AS KetQua
FROM (
    -- (DimDate và DimStatus không đếm dòng đặc biệt -1 "không xác định")
    SELECT N'DimDate' AS TenBang, (SELECT COUNT(*) FROM DimDate WHERE DateKey > 0) AS SoDong, 1227 AS SoDongMongDoi UNION ALL
    SELECT N'DimRace',            (SELECT COUNT(*) FROM DimRace),                      1125   UNION ALL
    SELECT N'DimCircuit',         (SELECT COUNT(*) FROM DimCircuit),                   77     UNION ALL
    SELECT N'DimDriver (hiện hành)', (SELECT COUNT(*) FROM DimDriver WHERE IsCurrent = 1), 861 UNION ALL
    SELECT N'DimConstructor',     (SELECT COUNT(*) FROM DimConstructor),               212    UNION ALL
    SELECT N'DimStatus',          (SELECT COUNT(*) FROM DimStatus WHERE StatusKey > 0), 139   UNION ALL
    SELECT N'DimSeason',          (SELECT COUNT(*) FROM DimSeason),                    75     UNION ALL
    SELECT N'FactRaceResult',     (SELECT COUNT(*) FROM FactRaceResult),               26759  UNION ALL
    SELECT N'FactQualifying',     (SELECT COUNT(*) FROM FactQualifying),               8946   UNION ALL   -- chỉ từ 2003
    SELECT N'FactPitStop',        (SELECT COUNT(*) FROM FactPitStop),                  11371  UNION ALL
    SELECT N'FactDriverStanding', (SELECT COUNT(*) FROM FactDriverStanding),           34863  UNION ALL
    SELECT N'FactRaceWeekend',    (SELECT COUNT(*) FROM FactRaceWeekend),              26668  UNION ALL   -- số cặp (chặng, tay đua) khác nhau
    SELECT N'FactDriverSeason',   (SELECT COUNT(*) FROM FactDriverSeason),             3211          -- số cặp (mùa, tay đua) khác nhau
) x;

-- 2. Mốc nạp tăng dần và nhật ký các lần chạy ETL
SELECT * FROM ETL_Control;
SELECT LogID, RunTime, TableName, RowsLoaded, RowsUpdated, TotalRows, FromDate, ToDate FROM ETL_Log ORDER BY LogID DESC;

-- 3. Kiểm tra làm sạch dữ liệu trong Stage/Kho
SELECT Country, COUNT(*) AS SoTruongDua FROM DimCircuit WHERE Country IN (N'USA', N'United States') GROUP BY Country;  -- chỉ còn 'USA'
SELECT StatusGroup, COUNT(*) AS SoTrangThai FROM DimStatus WHERE StatusKey > 0 GROUP BY StatusGroup;                    -- 3 nhóm

-- 4. Toàn vẹn tham chiếu: không có dòng sự kiện nào mất khoá (luôn = 0 nhờ khoá ngoại)
SELECT COUNT(*) AS DongMoCoi FROM FactRaceResult f LEFT JOIN DimDriver d ON d.DriverKey = f.DriverKey WHERE d.DriverKey IS NULL;

-- 5. Mỗi tay đua đúng MỘT phiên bản hiện hành (luôn rỗng; có thêm chỉ mục duy nhất UX_DimDriver_Current)
SELECT DriverID, COUNT(*) AS SoPhienBanHienHanh FROM DimDriver WHERE IsCurrent = 1 GROUP BY DriverID HAVING COUNT(*) > 1;

-- 6. Không nạp trùng sự kiện theo KHOÁ NGHIỆP VỤ (mã gốc), kể cả khi tay đua có nhiều phiên bản SCD (luôn rỗng)
SELECT r.RaceID, d.DriverID, f.StopNumber, COUNT(*) AS SoLan
FROM FactPitStop f JOIN DimRace r ON r.RaceKey = f.RaceKey JOIN DimDriver d ON d.DriverKey = f.DriverKey
GROUP BY r.RaceID, d.DriverID, f.StopNumber HAVING COUNT(*) > 1;
SELECT r.RaceID, d.DriverID, COUNT(*) AS SoLan
FROM FactDriverStanding f JOIN DimRace r ON r.RaceKey = f.RaceKey JOIN DimDriver d ON d.DriverKey = f.DriverKey
GROUP BY r.RaceID, d.DriverID HAVING COUNT(*) > 1;

-- 7. Hạt của FactRaceResult là 1 bản ghi kết quả (ResultID): dữ liệu 1950–1978 có 85 cặp (chặng, tay đua)
--    mang nhiều bản ghi (91 bản ghi dư) – đây là dữ liệu lịch sử thật, không phải lỗi ETL
SELECT COUNT(*) AS SoCap, SUM(SoBanGhi) AS SoBanGhi, SUM(SoBanGhi) - COUNT(*) AS SoBanGhiDu
FROM (SELECT RaceKey, DriverKey, COUNT(*) AS SoBanGhi FROM FactRaceResult GROUP BY RaceKey, DriverKey HAVING COUNT(*) > 1) x;

-- 8. Số xe thực tế (CarNumber) đối chiếu với nguồn: số dòng lệch phải = 0
SELECT COUNT(*) AS SoDongLechSoXe
FROM FactRaceResult f JOIN F1_SOURCE.dbo.results s ON s.resultId = f.ResultID
WHERE ISNULL(f.CarNumber, -1) <> ISNULL(TRY_CAST(s.[number] AS INT), -1);

-- 9. FactRaceWeekend (ảnh chụp tích luỹ): số dòng theo mốc. Sau nạp đầy đủ chỉ còn mốc 3 và 4
--    (469 lượt có kết quả đua nhưng nguồn không ghi tay đua đó trên bảng xếp hạng sau chặng: 450 lượt ở các mùa
--     1992–2011, 19 lượt trước 1991; phần lớn là bỏ cuộc và không ghi điểm – thiếu sót của chính bộ dữ liệu Ergast)
SELECT MilestoneLevel, CurrentStage, COUNT(*) AS SoDong FROM FactRaceWeekend GROUP BY MilestoneLevel, CurrentStage ORDER BY MilestoneLevel;

-- 10. Tích hợp đúng: tổng điểm cả cuối tuần trong kho = tổng điểm đua chính + Sprint ở nguồn (chênh lệch phải = 0)
SELECT (SELECT SUM(WeekendPoints) FROM FactRaceWeekend) AS DiemTrongKho,
       (SELECT SUM(points) FROM F1_SOURCE.dbo.results) + (SELECT SUM(points) FROM F1_SOURCE.dbo.sprint_results) AS DiemONguon,
       (SELECT SUM(WeekendPoints) FROM FactRaceWeekend)
     - (SELECT SUM(points) FROM F1_SOURCE.dbo.results) - (SELECT SUM(points) FROM F1_SOURCE.dbo.sprint_results) AS ChenhLech;

-- 11. FactDriverSeason: điểm tự cộng (đua chính + Sprint) so với điểm chính thức trên bảng xếp hạng.
--     Từ 1991 phải khớp 100%; trước 1991 lệch ở 50 cặp mùa–tay đua vì luật "chỉ tính N kết quả tốt nhất"
SELECT CASE WHEN s.SeasonKey >= 1991 THEN N'Từ 1991' ELSE N'Trước 1991' END AS GiaiDoan,
       COUNT(*) AS SoCapMuaTayDua,
       SUM(CASE WHEN f.IsPointsMatched = 0 THEN 1 ELSE 0 END) AS SoCapLech
FROM FactDriverSeason f JOIN DimSeason s ON s.SeasonKey = f.SeasonKey
WHERE f.OfficialPoints IS NOT NULL
GROUP BY CASE WHEN s.SeasonKey >= 1991 THEN N'Từ 1991' ELSE N'Trước 1991' END;

-- 12. Số pole hợp lý: mỗi chặng đúng 1 pole => tổng pole của mùa = số chặng của mùa.
--     Từ 1965 không mùa nào lệch; trước 1965 lệch ở 8 mùa (dữ liệu xuất phát thời đầu thiếu hoặc nhiều tay đua chung xe)
SELECT CASE WHEN s.SeasonKey >= 1965 THEN N'Từ 1965' ELSE N'Trước 1965' END AS GiaiDoan,
       SUM(CASE WHEN x.SoPole <> s.RaceCount THEN 1 ELSE 0 END) AS SoMuaLech
FROM DimSeason s JOIN (SELECT SeasonKey, SUM(Poles) AS SoPole FROM FactDriverSeason GROUP BY SeasonKey) x ON x.SeasonKey = s.SeasonKey
GROUP BY CASE WHEN s.SeasonKey >= 1965 THEN N'Từ 1965' ELSE N'Trước 1965' END;

-- 13. CHỌN LỌC KHÔNG LÀM MẤT THÔNG TIN CẦN DÙNG:
--     (a) lap_times không nạp từng vòng nhưng tổng số vòng, vòng nhanh nhất, tổng thời gian trong kho khớp nguồn
SELECT (SELECT SUM(LapCount) FROM FactRaceWeekend)                        AS SoVongTrongKho,
       (SELECT COUNT(*)      FROM F1_SOURCE.dbo.lap_times)                AS SoVongONguon,
       (SELECT COUNT(*)      FROM FactRaceWeekend WHERE LapCount IS NOT NULL) AS SoCapCoThoiGianVong,
       (SELECT MIN(BestLapMs) FROM FactRaceWeekend)                       AS VongNhanhNhatKho,
       (SELECT MIN(milliseconds) FROM F1_SOURCE.dbo.lap_times)            AS VongNhanhNhatNguon,
       (SELECT SUM(CAST(TotalLapMs AS BIGINT)) FROM FactRaceWeekend)       AS TongMsKho,
       (SELECT SUM(CAST(milliseconds AS BIGINT)) FROM F1_SOURCE.dbo.lap_times) AS TongMsNguon;
--     (b) phân hạng: kho có đúng số dòng của nguồn từ 2003, không có dòng nào trước 2003
SELECT (SELECT COUNT(*) FROM FactQualifying) AS PhanHangTrongKho,
       (SELECT COUNT(*) FROM F1_SOURCE.dbo.qualifying q JOIN F1_SOURCE.dbo.races ra ON ra.raceId = q.raceId WHERE ra.[year] >= 2003) AS PhanHangNguonTu2003,
       (SELECT COUNT(*) FROM FactQualifying f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.Season < 2003) AS DongTruoc2003;

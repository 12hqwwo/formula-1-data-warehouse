/* =====================================================================
   KIỂM THỬ – DEMO NẠP TĂNG DẦN (INCREMENTAL LOAD) VÀ SCD
   Thứ tự đúng như nhóm đã chạy khi viết báo cáo:
     A1 (xoá mùa 2024, lùi mốc) + B2 (sửa nguồn)  ->  chạy 0_Master một lần  ->  A3/B4 xem kết quả
     C: kiểm thử chống nạp trùng sau SCD
     D: ảnh chụp tích luỹ FactRaceWeekend – D1 → 0_Master → D2; D3 → 0_Master → D4; D5 → 0_Master → D6
   ===================================================================== */
USE F1_DWH;
GO
-- B1. Trạng thái trước khi thay đổi
SELECT DriverKey, DriverID, FullName, DriverNumber, StartDate, EndDate, IsCurrent FROM DimDriver WHERE DriverID = 830;   -- Max Verstappen
SELECT ConstructorKey, ConstructorID, ConstructorName FROM DimConstructor WHERE ConstructorID = 9;                        -- Red Bull
GO
/* ---------------------------------------------------------------------
   A1. NẠP TĂNG DẦN: giả lập kho "chỉ có đến hết 2023" – xoá sự kiện mùa 2024, lùi mốc
   --------------------------------------------------------------------- */
DELETE f FROM FactRaceResult     f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.Season = 2024;
DELETE f FROM FactQualifying     f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.Season = 2024;
DELETE f FROM FactPitStop        f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.Season = 2024;
DELETE f FROM FactDriverStanding f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.Season = 2024;
DELETE f FROM FactRaceWeekend    f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.Season = 2024;
DELETE FROM FactDriverSeason WHERE SeasonKey = 2024;
UPDATE ETL_Control SET LastRaceDate = '2023-12-31' WHERE ID = 1;
/* ---------------------------------------------------------------------
   B2. SCD: thay đổi danh mục ở nguồn
       (a) SCD loại 2: số xe ĐĂNG KÝ của Verstappen trong danh mục drivers 33 -> 1
       (b) SCD loại 1: sửa tên đội 'Red Bull' thành 'Red Bull Racing'
   Lưu ý: nguồn không có ngày hiệu lực, nên StartDate của phiên bản mới là NGÀY KHO GHI NHẬN thay đổi.
   Số xe thực tế ở từng chặng nằm ở FactRaceResult.CarNumber (results.number), không phụ thuộc SCD.
   --------------------------------------------------------------------- */
UPDATE F1_SOURCE.dbo.drivers      SET [number] = 1                  WHERE driverId = 830;
UPDATE F1_SOURCE.dbo.constructors SET [name]   = N'Red Bull Racing' WHERE constructorId = 9;
GO
-- >>> Chạy gói SSIS 0_Master.dtsx <<<

-- A3. Nhật ký: lần chạy chỉ nạp mùa 2024 (479 kết quả, 479 phân hạng, 825 pit, 519 xếp hạng,
--     479 dòng cuối tuần đua – gồm số liệu 26.574 vòng đã tổng hợp, 24 dòng tổng hợp tay đua × mùa 2024)
SELECT TOP 7 RunTime, TableName, RowsLoaded, RowsUpdated, TotalRows, FromDate, ToDate FROM ETL_Log ORDER BY LogID DESC;
SELECT * FROM ETL_Control;
-- B4. SCD: Verstappen có 2 phiên bản; Red Bull chỉ đổi tên
SELECT DriverKey, DriverID, FullName, DriverNumber, StartDate, EndDate, IsCurrent FROM DimDriver WHERE DriverID = 830;
SELECT ConstructorKey, ConstructorID, ConstructorName FROM DimConstructor WHERE ConstructorID = 9;
-- Số xe THỰC TẾ theo từng kết quả (đúng nguồn: 141 lần số 33 mùa 2015–2021, 68 lần số 1 mùa 2022–2024)
SELECT f.CarNumber, MIN(r.Season) AS TuMua, MAX(r.Season) AS DenMua, COUNT(*) AS SoKetQua
FROM FactRaceResult f JOIN DimRace r ON r.RaceKey = f.RaceKey JOIN DimDriver d ON d.DriverKey = f.DriverKey
WHERE d.DriverID = 830 GROUP BY f.CarNumber;
-- Phiên bản danh mục mà kết quả được gắn khi nạp (phụ thuộc thời điểm nạp, KHÔNG phải số xe thực tế)
SELECT d.DriverKey, d.DriverNumber AS SoXeDanhMuc, COUNT(*) AS SoKetQua
FROM FactRaceResult f JOIN DimDriver d ON d.DriverKey = f.DriverKey WHERE d.DriverID = 830 GROUP BY d.DriverKey, d.DriverNumber;
GO
/* ---------------------------------------------------------------------
   C. KIỂM THỬ CHỐNG NẠP TRÙNG SAU SCD
   Lùi mốc về 2023-11-01: gói 1 đọc lại các chặng cuối 2023 (Verstappen đã nạp với phiên bản cũ) và mùa 2024.
   Gói 3 chống trùng theo khoá nghiệp vụ (RaceID, DriverID, …) nên RowsLoaded phải = 0
   dù Stage đọc lại 539 kết quả (RowsRead trong ETL_RowCount). FactRaceWeekend: 0 dòng thêm, 0 dòng cập nhật
   (không có mốc mới); FactDriverSeason: 46 dòng của mùa 2023–2024 được tính lại, không thêm dòng.
   --------------------------------------------------------------------- */
UPDATE ETL_Control SET LastRaceDate = '2023-11-01' WHERE ID = 1;
GO
-- >>> Chạy gói SSIS 0_Master.dtsx <<<
SELECT TOP 7 RunTime, TableName, RowsLoaded, RowsUpdated, TotalRows, FromDate, ToDate FROM ETL_Log ORDER BY LogID DESC;
SELECT TableName, RowsRead AS SoDongDocTuStage, RowsBefore AS SoDongTruocKhiNap FROM ETL_RowCount;
GO
/* ---------------------------------------------------------------------
   D. ẢNH CHỤP TÍCH LUỸ (FactRaceWeekend): một dòng đi qua từng mốc qua NHIỀU lần nạp
   Giả lập dữ liệu về dần như thực tế, với 2 chặng cuối mùa 2024:
     - Qatar (chặng 23, raceId 1143): đã xong phân hạng và Sprint;
     - Abu Dhabi (chặng 24, raceId 1144): mới xong phân hạng.
   Kết quả đua chính, bảng xếp hạng, pit, vòng đua của 2 chặng này được tạm cất sang bảng tam_* ở nguồn
   rồi trả về theo 2 đợt (D3: kết quả đua; D5: bảng xếp hạng) – mỗi đợt chạy ETL một lần.
   Kho lùi về hết chặng 22 (Las Vegas, 23/11/2024).
   --------------------------------------------------------------------- */
-- D1. Tạm cất dữ liệu "chưa diễn ra" ở nguồn
USE F1_SOURCE;
SELECT * INTO dbo.tam_results          FROM dbo.results          WHERE raceId IN (1143, 1144);
SELECT * INTO dbo.tam_driver_standings FROM dbo.driver_standings WHERE raceId IN (1143, 1144);
SELECT * INTO dbo.tam_pit_stops        FROM dbo.pit_stops        WHERE raceId IN (1143, 1144);
SELECT * INTO dbo.tam_lap_times        FROM dbo.lap_times        WHERE raceId IN (1143, 1144);
DELETE FROM dbo.results          WHERE raceId IN (1143, 1144);
DELETE FROM dbo.driver_standings WHERE raceId IN (1143, 1144);
DELETE FROM dbo.pit_stops        WHERE raceId IN (1143, 1144);
DELETE FROM dbo.lap_times        WHERE raceId IN (1143, 1144);
-- Kho lùi về hết Las Vegas
USE F1_DWH;
DELETE f FROM FactRaceResult     f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.RaceID IN (1143, 1144);
DELETE f FROM FactQualifying     f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.RaceID IN (1143, 1144);
DELETE f FROM FactPitStop        f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.RaceID IN (1143, 1144);
DELETE f FROM FactDriverStanding f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.RaceID IN (1143, 1144);
DELETE f FROM FactRaceWeekend    f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.RaceID IN (1143, 1144);
UPDATE ETL_Control SET LastRaceDate = '2024-11-23' WHERE ID = 1;
GO
-- >>> Chạy gói SSIS 0_Master.dtsx (lần 1) <<<
-- D2. Hai chặng xuất hiện trong FactRaceWeekend ở mốc dở dang: Qatar = 2 (đã đua Sprint), Abu Dhabi = 1 (đã phân hạng).
--     Mốc KHÔNG dời (vẫn 2024-11-23) vì hai chặng chưa đủ mốc cuối → lần sau được đọc lại.
SELECT r.RaceName, f.CurrentStage, COUNT(*) AS SoTayDua, SUM(f.WeekendPoints) AS TongDiem, MIN(f.InsertedAt) AS TaoLuc, MAX(f.UpdatedAt) AS CapNhatLuc
FROM FactRaceWeekend f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.RaceID IN (1143, 1144) GROUP BY r.RaceName, f.CurrentStage;
SELECT d.FullName, r.RaceName, f.QualiPosition, f.SprintPosition, f.SprintPoints, f.FinishPosition, f.WeekendPoints, f.StandingPosition, f.CurrentStage
FROM FactRaceWeekend f JOIN DimRace r ON r.RaceKey = f.RaceKey JOIN DimDriver d ON d.DriverKey = f.DriverKey
WHERE r.RaceID IN (1143, 1144) AND d.DriverID = 830;
SELECT TOP 7 RunTime, TableName, RowsLoaded, RowsUpdated, TotalRows, FromDate, ToDate FROM ETL_Log ORDER BY LogID DESC;
GO
-- D3. Đua chính xong: trả kết quả đua, pit, vòng đua về nguồn (bảng xếp hạng CHƯA công bố)
USE F1_SOURCE;
INSERT INTO dbo.results   SELECT * FROM dbo.tam_results;
INSERT INTO dbo.pit_stops SELECT * FROM dbo.tam_pit_stops;
INSERT INTO dbo.lap_times SELECT * FROM dbo.tam_lap_times;
DROP TABLE dbo.tam_results, dbo.tam_pit_stops, dbo.tam_lap_times;
USE F1_DWH;
GO
-- >>> Chạy gói SSIS 0_Master.dtsx (lần 2) <<<
-- D4. 40 dòng đã có được CẬP NHẬT lên mốc 3 (RowsUpdated = 40, RowsLoaded = 0 ở FactRaceWeekend);
--     FactRaceResult thêm 40 dòng; mốc vẫn 2024-11-23 vì chưa có bảng xếp hạng.
SELECT r.RaceName, f.CurrentStage, COUNT(*) AS SoTayDua, SUM(f.WeekendPoints) AS TongDiem, MIN(f.InsertedAt) AS TaoLuc, MAX(f.UpdatedAt) AS CapNhatLuc
FROM FactRaceWeekend f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.RaceID IN (1143, 1144) GROUP BY r.RaceName, f.CurrentStage;
SELECT d.FullName, r.RaceName, f.QualiPosition, f.SprintPosition, f.SprintPoints, f.FinishPosition, f.WeekendPoints, f.StandingPosition, f.CurrentStage
FROM FactRaceWeekend f JOIN DimRace r ON r.RaceKey = f.RaceKey JOIN DimDriver d ON d.DriverKey = f.DriverKey
WHERE r.RaceID IN (1143, 1144) AND d.DriverID = 830;
SELECT TOP 7 RunTime, TableName, RowsLoaded, RowsUpdated, TotalRows, FromDate, ToDate FROM ETL_Log ORDER BY LogID DESC;
GO
-- D5. Bảng xếp hạng sau 2 chặng được công bố: trả về nguồn
USE F1_SOURCE;
INSERT INTO dbo.driver_standings SELECT * FROM dbo.tam_driver_standings;
DROP TABLE dbo.tam_driver_standings;
USE F1_DWH;
GO
-- >>> Chạy gói SSIS 0_Master.dtsx (lần 3) <<<
-- D6. 40 dòng được CẬP NHẬT lên mốc 4 (RowsUpdated = 40); FactDriverStanding thêm 47 dòng;
--     mốc dời tới 2024-12-08; FactDriverSeason mùa 2024 được tính lại (Verstappen 437 điểm, hạng 1).
SELECT r.RaceName, f.CurrentStage, COUNT(*) AS SoTayDua, SUM(f.WeekendPoints) AS TongDiem, MIN(f.InsertedAt) AS TaoLuc, MAX(f.UpdatedAt) AS CapNhatLuc
FROM FactRaceWeekend f JOIN DimRace r ON r.RaceKey = f.RaceKey WHERE r.RaceID IN (1143, 1144) GROUP BY r.RaceName, f.CurrentStage;
SELECT d.FullName, r.RaceName, f.QualiPosition, f.SprintPosition, f.SprintPoints, f.FinishPosition, f.WeekendPoints, f.StandingPosition, f.CurrentStage
FROM FactRaceWeekend f JOIN DimRace r ON r.RaceKey = f.RaceKey JOIN DimDriver d ON d.DriverKey = f.DriverKey
WHERE r.RaceID IN (1143, 1144) AND d.DriverID = 830;
SELECT TOP 7 RunTime, TableName, RowsLoaded, RowsUpdated, TotalRows, FromDate, ToDate FROM ETL_Log ORDER BY LogID DESC;
SELECT d.FullName, f.TotalPoints, f.OfficialPoints, f.OfficialPosition FROM FactDriverSeason f JOIN DimDriver d ON d.DriverKey = f.DriverKey
WHERE f.SeasonKey = 2024 AND f.OfficialPosition <= 3 ORDER BY f.OfficialPosition;
GO
-- (Tuỳ chọn) Trả nguồn về như cũ – lưu ý: lần ETL sau sẽ tạo thêm một phiên bản SCD2 cho Verstappen
-- UPDATE F1_SOURCE.dbo.drivers      SET [number] = 33        WHERE driverId = 830;
-- UPDATE F1_SOURCE.dbo.constructors SET [name]   = N'Red Bull' WHERE constructorId = 9;

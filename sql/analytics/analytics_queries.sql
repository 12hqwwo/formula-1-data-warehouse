/* =====================================================================
   PHÂN TÍCH – TRUY VẤN PHÂN TÍCH TRÊN KHO F1_DWH
   Mỗi truy vấn trả lời một câu hỏi và minh hoạ một phép OLAP.
   Bôi đen từng truy vấn rồi bấm F5 để chạy riêng.
   ===================================================================== */
USE F1_DWH;
GO

/* Q1. Top 10 tay đua nhiều chiến thắng nhất trong dữ liệu 1950–2024
       Phép OLAP: CUỘN LÊN (roll-up) – gộp từ từng chặng lên toàn bộ lịch sử */
SELECT TOP 10 d.FullName        AS TayDua,
       SUM(f.IsWin)             AS SoLanThang,
       SUM(f.IsPodium)          AS SoLanLenBuc,
       SUM(f.Points)            AS TongDiem
FROM FactRaceResult f
JOIN DimDriver d ON d.DriverKey = f.DriverKey
GROUP BY d.DriverID, d.FullName        -- nhóm theo mã tay đua: gộp mọi phiên bản SCD2 của một người
ORDER BY SoLanThang DESC,
         1.0 * SUM(f.IsWin) / COUNT(*) DESC;  -- phá hoà: Jim Clark và Niki Lauda cùng 25 trận thắng -> ưu tiên tỉ lệ thắng cao hơn

/* Q2. Nhà vô địch của mỗi mùa giải
       Lấy bảng xếp hạng tại CHẶNG CUỐI của mùa (Round lớn nhất).
       Lưu ý: TotalPoints là số luỹ kế nên KHÔNG dùng SUM. */
SELECT r.Season            AS MuaGiai,
       d.FullName          AS NhaVoDich,
       s.TotalPoints       AS TongDiem,
       s.TotalWins         AS SoLanThang
FROM FactDriverStanding s
JOIN DimRace   r ON r.RaceKey   = s.RaceKey
JOIN DimDriver d ON d.DriverKey = s.DriverKey
WHERE s.StandingPosition = 1
  AND r.[Round] = (SELECT MAX(r2.[Round]) FROM DimRace r2 WHERE r2.Season = r.Season)
ORDER BY r.Season DESC;

/* Q3. Tỉ lệ KHÔNG ĐƯỢC XẾP HOÀN THÀNH theo thập kỷ (gồm cả bỏ cuộc, không vượt phân hạng, rút lui, bị loại)
       Phép OLAP: KHOAN XUỐNG (drill-down) – từ thập kỷ xuống nhóm trạng thái */
SELECT t.Decade                                               AS ThapKy,
       COUNT(*)                                               AS SoLuotDua,
       SUM(CASE WHEN f.IsFinished = 0 THEN 1 ELSE 0 END)      AS SoLuotKhongHoanThanh,
       CAST(100.0 * SUM(CASE WHEN f.IsFinished = 0 THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,1)) AS TiLePhanTram
FROM FactRaceResult f
JOIN DimDate t ON t.DateKey = f.DateKey
GROUP BY t.Decade
ORDER BY t.Decade;

-- Q3a. Khoan xuống thêm một mức: thập kỷ → nhóm trạng thái → trạng thái cụ thể (thập kỷ 1980)
SELECT s.StatusGroup AS NhomTrangThai, s.StatusName AS TrangThai, COUNT(*) AS SoLuot
FROM FactRaceResult f
JOIN DimDate   t ON t.DateKey   = f.DateKey
JOIN DimStatus s ON s.StatusKey = f.StatusKey
WHERE t.Decade = N'1980s'
GROUP BY s.StatusGroup, s.StatusName
ORDER BY SoLuot DESC;

/* Q3b. Tỉ lệ BỎ CUỘC TRONG KHI ĐUA theo thập kỷ – chỉ tính các lượt ĐÃ XUẤT PHÁT
        (loại 'Did not qualify', 'Did not prequalify', '107% Rule', 'Withdrew' khỏi mẫu số; 'Disqualified'/'Excluded' không tính là bỏ cuộc).
        Một số ít lượt 'Injury', 'Driver unwell' có thể là không xuất phát nhưng nguồn không phân biệt nên vẫn để trong mẫu số.
        Chỉ tiêu Q3 ở trên (không được xếp hoàn thành) rộng hơn vì gồm cả lượt không xuất phát. */
SELECT t.Decade AS ThapKy,
       COUNT(*) AS SoLuotXuatPhat,
       SUM(CASE WHEN f.IsFinished = 0 AND s.StatusName NOT IN (N'Disqualified', N'Excluded') THEN 1 ELSE 0 END) AS SoLuotBoCuoc,
       CAST(100.0 * SUM(CASE WHEN f.IsFinished = 0 AND s.StatusName NOT IN (N'Disqualified', N'Excluded') THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,1)) AS TiLeBoCuoc
FROM FactRaceResult f
JOIN DimStatus s ON s.StatusKey = f.StatusKey
JOIN DimDate   t ON t.DateKey   = f.DateKey
WHERE s.StatusName NOT IN (N'Did not qualify', N'Did not prequalify', N'107% Rule', N'Withdrew')
GROUP BY t.Decade
ORDER BY t.Decade;

/* Q4. Tổng điểm của các đội đua trong mùa giải 2024
       Phép OLAP: CẮT LÁT (slice) – cố định chiều thời gian ở Season = 2024 */
SELECT c.ConstructorName AS DoiDua,
       SUM(f.Points)     AS TongDiem,
       SUM(f.IsWin)      AS SoLanThang
FROM FactRaceResult f
JOIN DimRace        r ON r.RaceKey        = f.RaceKey
JOIN DimConstructor c ON c.ConstructorKey = f.ConstructorKey
WHERE r.Season = 2024
GROUP BY c.ConstructorName
ORDER BY TongDiem DESC;

/* Q5. Xuất phát đầu tiên thì xác suất thắng bao nhiêu? (theo thập kỷ) */
SELECT t.Decade AS ThapKy,
       COUNT(*) AS SoLanXuatPhatDau,
       SUM(f.IsWin) AS SoLanThang,
       CAST(100.0 * SUM(f.IsWin) / COUNT(*) AS DECIMAL(5,1)) AS TiLeThangPhanTram
FROM FactRaceResult f
JOIN DimDate t ON t.DateKey = f.DateKey
WHERE f.GridPosition = 1
GROUP BY t.Decade
ORDER BY t.Decade;

/* Q6. Đội có thời gian vào pit trung bình nhanh nhất mỗi mùa (2011–2024)
       Bỏ các lần vào pit trên 60 giây (do cờ đỏ, sửa xe) để không làm lệch kết quả */
WITH pit AS (
    SELECT r.Season, c.ConstructorName,
           AVG(p.DurationMs) / 1000.0 AS GiayTrungBinh
    FROM FactPitStop p
    JOIN DimRace        r ON r.RaceKey        = p.RaceKey
    JOIN DimConstructor c ON c.ConstructorKey = p.ConstructorKey
    WHERE p.DurationMs <= 60000
    GROUP BY r.Season, c.ConstructorName
    HAVING COUNT(*) >= 20
), xep_hang AS (
    SELECT *, RANK() OVER (PARTITION BY Season ORDER BY GiayTrungBinh) AS Hang
    FROM pit
)
SELECT Season AS MuaGiai, ConstructorName AS DoiDua, CAST(GiayTrungBinh AS DECIMAL(6,2)) AS GiayTrungBinh
FROM xep_hang
WHERE Hang = 1
ORDER BY Season;

/* Q7. Vòng đua nhanh nhất từng ghi nhận ở mỗi trường đua (từ 1996)
       Kho không lưu từng vòng (589.081 dòng); câu hỏi chỉ cần vòng nhanh nhất nên dùng BestLapMs
       đã tổng hợp sẵn trong FactRaceWeekend (1 dòng / tay đua / chặng) */
SELECT c.CircuitName AS TruongDua, c.Country AS QuocGia,
       CAST(MIN(l.BestLapMs) / 1000.0 AS DECIMAL(8,3)) AS VongNhanhNhatGiay
FROM FactRaceWeekend l
JOIN DimCircuit c ON c.CircuitKey = l.CircuitKey
WHERE l.BestLapMs IS NOT NULL
GROUP BY c.CircuitName, c.Country
ORDER BY VongNhanhNhatGiay;

/* Q8. Số chiến thắng của 5 đội lớn theo từng thập kỷ
       Phép OLAP: XOAY (pivot) – đưa thập kỷ thành các cột */
SELECT DoiDua, [1950s], [1960s], [1970s], [1980s], [1990s], [2000s], [2010s], [2020s]
FROM (
    SELECT c.ConstructorName AS DoiDua, t.Decade, f.IsWin
    FROM FactRaceResult f
    JOIN DimConstructor c ON c.ConstructorKey = f.ConstructorKey
    JOIN DimDate        t ON t.DateKey        = f.DateKey
    WHERE c.ConstructorID IN (6, 1, 131, 9, 3)   -- Ferrari, McLaren, Mercedes, Red Bull, Williams: lọc theo MÃ đội (ổn định), không theo tên
) nguon
PIVOT (SUM(IsWin) FOR Decade IN ([1950s], [1960s], [1970s], [1980s], [1990s], [2000s], [2010s], [2020s])) bang_xoay
ORDER BY DoiDua;

/* Q9. PHÂN HẠNG (FactQualifying) – kho chỉ nạp phân hạng từ 2003 vì trước đó bảng qualifying của nguồn không đầy đủ
       (1994: 15/16 chặng, 2001: 1/17 chặng); điều kiện Season >= 2003 giữ lại để câu truy vấn tự giải thích.
   Q9a. Tay đua giành vị trí số 1 phân hạng (pole) nhiều nhất */
SELECT TOP 10 d.FullName AS TayDua,
       SUM(CASE WHEN q.QualiPosition = 1 THEN 1 ELSE 0 END) AS SoLanPole,
       COUNT(*)                                             AS SoLanPhanHang,
       CAST(AVG(1.0 * q.QualiPosition) AS DECIMAL(4,1))     AS ViTriPhanHangTB
FROM FactQualifying q
JOIN DimRace   r ON r.RaceKey   = q.RaceKey
JOIN DimDriver d ON d.DriverKey = q.DriverKey
WHERE r.Season >= 2003
GROUP BY d.DriverID, d.FullName
ORDER BY SoLanPole DESC, ViTriPhanHangTB;

/* Q9b. Vị trí phân hạng ảnh hưởng thế nào tới kết quả? Ghép HAI bảng sự kiện qua các chiều dùng chung
        (drill-across): FactQualifying và FactRaceResult cùng chặng (RaceKey) và cùng tay đua (DriverID). */
SELECT q.QualiPosition AS ViTriPhanHang,
       COUNT(*)                                          AS SoLuot,
       CAST(100.0 * SUM(f.IsWin)    / COUNT(*) AS DECIMAL(5,1)) AS TiLeThang,
       CAST(100.0 * SUM(f.IsPodium) / COUNT(*) AS DECIMAL(5,1)) AS TiLeLenBuc
FROM FactQualifying q
JOIN DimRace   r  ON r.RaceKey   = q.RaceKey
JOIN DimDriver dq ON dq.DriverKey = q.DriverKey
JOIN FactRaceResult f ON f.RaceKey = q.RaceKey
JOIN DimDriver df ON df.DriverKey = f.DriverKey AND df.DriverID = dq.DriverID
WHERE r.Season >= 2003 AND q.QualiPosition <= 10
GROUP BY q.QualiPosition
ORDER BY q.QualiPosition;

/* Q10. (FactRaceWeekend – ảnh chụp tích luỹ) Điểm các đội mùa 2024 GỒM CẢ SPRINT
        Q4 chỉ cộng điểm đua chính nên thấp hơn bảng xếp hạng chính thức; FactRaceWeekend đã gộp Sprint
        vào cùng một dòng nên tổng điểm khớp bảng xếp hạng đội chính thức (McLaren 666, Ferrari 652, …). */
SELECT c.ConstructorName                 AS DoiDua,
       SUM(ISNULL(w.RacePoints, 0))      AS DiemDuaChinh,
       SUM(ISNULL(w.SprintPoints, 0))    AS DiemSprint,
       SUM(w.WeekendPoints)              AS TongDiem
FROM FactRaceWeekend w
JOIN DimRace        r ON r.RaceKey        = w.RaceKey
JOIN DimConstructor c ON c.ConstructorKey = w.ConstructorKey
WHERE r.Season = 2024
GROUP BY c.ConstructorName
ORDER BY TongDiem DESC;

/* Q11. (FactDriverSeason – bảng tổng hợp) Mùa nào người có NHIỀU ĐIỂM NHẤT lại KHÔNG vô địch?
        Trước 1991 chỉ tính N kết quả tốt nhất ("bỏ điểm"), nên điểm tự cộng có thể khác điểm chính thức. */
WITH x AS (
    SELECT f.SeasonKey, d.FullName, f.TotalPoints, f.OfficialPoints, f.OfficialPosition,
           RANK() OVER (PARTITION BY f.SeasonKey ORDER BY f.TotalPoints DESC) AS HangTheoDiemTuCong
    FROM FactDriverSeason f JOIN DimDriver d ON d.DriverKey = f.DriverKey)
SELECT a.SeasonKey AS MuaGiai,
       a.FullName  AS NhieuDiemNhat, a.TotalPoints AS DiemTuCong, a.OfficialPoints AS DiemChinhThuc,
       b.FullName  AS NhaVoDich,     b.TotalPoints AS DiemTuCongNVD, b.OfficialPoints AS DiemChinhThucNVD
FROM x a JOIN x b ON b.SeasonKey = a.SeasonKey AND b.OfficialPosition = 1
WHERE a.HangTheoDiemTuCong = 1 AND a.OfficialPosition <> 1
ORDER BY a.SeasonKey;


/* =====================================================================
   BƯỚC 3 – TẠO KHO DỮ LIỆU F1_DWH (lược đồ hình sao theo Kimball)
   ---------------------------------------------------------------------
   Kho gồm:
     7 bảng chiều  : DimDate, DimRace, DimCircuit, DimDriver,
                     DimConstructor, DimStatus, DimSeason (chiều thu gọn theo mùa)
     6 bảng sự kiện, đủ 3 loại bảng sự kiện của Kimball + 1 bảng tổng hợp:
       - Giao dịch (transaction)        : FactRaceResult, FactQualifying, FactPitStop
       - Ảnh chụp định kỳ (periodic)    : FactDriverStanding
       - Ảnh chụp tích luỹ (accumulating): FactRaceWeekend – một dòng theo dõi cả cuối tuần đua,
                                           được CẬP NHẬT khi từng mốc (phân hạng → sprint → đua chính
                                           → bảng xếp hạng) hoàn tất
       - Bảng sự kiện tổng hợp (aggregate): FactDriverSeason – tính sẵn theo tay đua × mùa,
                                           điểm gồm cả Sprint, đối chiếu với điểm chính thức
   CHỌN LỌC DỮ LIỆU: kho chỉ chứa dữ liệu phục vụ 9 câu hỏi phân tích (Bảng 2.1 của báo cáo):
     - Bảng chiều chỉ giữ thuộc tính dùng để lọc, nhóm hoặc hiển thị: DimDate chỉ có các ngày có sự kiện (1.227 ngày,
       không sinh 27.394 ngày của lịch) và bỏ Ngày, Quý; DimDriver bỏ mã 3 chữ, ngày sinh; DimCircuit bỏ thành phố;
       DimSeason bỏ số chặng Sprint.
     - Không nạp: constructor_results, constructor_standings (điểm/hạng đội tính lại được từ FactRaceWeekend),
       seasons (chỉ có url); các cột url, mã viết tắt (driverRef…), toạ độ trường đua, giờ tập chạy fp1–fp3,
       chuỗi thời gian trùng lặp, results.time/milliseconds/rank/fastestLapSpeed…
     - lap_times (589.081 dòng) KHÔNG nạp ở hạt từng vòng: chỉ tổng hợp số vòng, vòng nhanh nhất, tổng thời gian
       mỗi tay đua × chặng vào FactRaceWeekend (11.041 cặp) – đủ cho câu hỏi "vòng nhanh nhất mỗi trường đua".
     - qualifying chỉ nạp từ 2003 (trước đó nguồn chỉ có phân hạng của một phần các chặng).
   Chạy file này SAU file 01 và 02. Dữ liệu được nạp vào kho bằng các gói SSIS.
   Chạy lại file này sẽ XOÁ kho cũ và tạo kho mới trống.
   ===================================================================== */
USE master;
GO
IF DB_ID('F1_DWH') IS NOT NULL
BEGIN
    ALTER DATABASE F1_DWH SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE F1_DWH;
END
GO
CREATE DATABASE F1_DWH;
GO
USE F1_DWH;
GO
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;   -- bắt buộc cho chỉ mục có lọc UX_DimDriver_Current (kể cả khi chạy bằng sqlcmd)
GO
/* =====================================================================
   PHẦN 1. CÁC BẢNG CHIỀU (DIMENSION)
   - Mỗi bảng chiều có một KHOÁ THAY THẾ (…Key) do kho tự sinh (IDENTITY)
     và giữ lại MÃ GỐC của nguồn (…ID) để đối chiếu khi nạp dữ liệu.
   - Riêng DimDate dùng khoá dạng số yyyymmdd (ví dụ 20240302).
   ===================================================================== */

-- 1.1 Chiều thời gian: mỗi dòng là một ngày CÓ SỰ KIỆN (ngày đua, phân hạng, Sprint) – không sinh đủ mọi ngày của lịch
--     Các câu hỏi chỉ phân tích theo thập kỷ, năm, tháng nên không giữ cột ngày trong tháng và quý.
CREATE TABLE DimDate (
    DateKey    INT          NOT NULL PRIMARY KEY,   -- yyyymmdd
    FullDate   DATE         NOT NULL,               -- ngày đầy đủ
    [Month]    TINYINT      NOT NULL,               -- tháng
    [Year]     SMALLINT     NOT NULL,               -- năm
    Decade     NVARCHAR(10) NOT NULL                -- thập kỷ, ví dụ '2020s'
);

-- 1.2 Chiều chặng đua: mỗi dòng là một chặng Grand Prix
CREATE TABLE DimRace (
    RaceKey   INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    RaceID    INT           NOT NULL,               -- mã chặng ở nguồn (races.raceId)
    RaceName  NVARCHAR(100) NOT NULL,               -- tên chặng
    Season    SMALLINT      NOT NULL,               -- mùa giải (năm)
    [Round]   TINYINT       NOT NULL                -- chặng thứ mấy trong mùa
);

-- 1.3 Chiều trường đua: mỗi dòng là một trường đua
CREATE TABLE DimCircuit (
    CircuitKey  INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    CircuitID   INT           NOT NULL,             -- mã ở nguồn (circuits.circuitId)
    CircuitName NVARCHAR(100) NOT NULL,             -- tên trường đua
    Country     NVARCHAR(50)  NULL                  -- quốc gia
);

-- 1.4 Chiều tay đua: SCD LOẠI 2 (lưu lịch sử) cho cột DriverNumber
--     DriverNumber = số xe ĐĂNG KÝ HIỆN TẠI của tay đua trong danh mục drivers.
--     Khi danh mục đổi số xe, dòng cũ được đóng (EndDate, IsCurrent = 0) và thêm phiên bản mới.
--     Nguồn KHÔNG có ngày hiệu lực của số xe, nên StartDate/EndDate là ngày KHO GHI NHẬN thay đổi,
--     không phải ngày số xe thực sự đổi. Số xe tay đua thực sự dùng ở từng chặng được lưu ở
--     FactRaceResult.CarNumber (lấy từ results.number).
--     Các cột FullName, Nationality là SCD LOẠI 1 (ghi đè – sửa lỗi). Không giữ mã 3 chữ và ngày sinh vì không câu hỏi nào dùng.
CREATE TABLE DimDriver (
    DriverKey    INT IDENTITY(1,1) NOT NULL PRIMARY KEY,  -- khoá thay thế: mỗi phiên bản một khoá
    DriverID     INT           NOT NULL,             -- mã ở nguồn (drivers.driverId) – khoá nghiệp vụ
    DriverNumber INT           NULL,                 -- số xe (SCD loại 2)
    FullName     NVARCHAR(101) NOT NULL,             -- họ tên (SCD loại 1)
    Nationality  NVARCHAR(50)  NULL,                 -- quốc tịch (SCD loại 1)
    StartDate    DATE          NOT NULL,             -- phiên bản có hiệu lực từ ngày
    EndDate      DATE          NULL,                 -- đến ngày (NULL = đang dùng)
    IsCurrent    BIT           NOT NULL DEFAULT 1    -- 1 = phiên bản hiện hành
);
CREATE INDEX IX_DimDriver_DriverID ON DimDriver (DriverID, IsCurrent);
-- Mỗi tay đua chỉ có đúng MỘT phiên bản hiện hành
CREATE UNIQUE INDEX UX_DimDriver_Current ON DimDriver (DriverID) WHERE IsCurrent = 1;

-- 1.5 Chiều đội đua: mỗi dòng là một đội đua
CREATE TABLE DimConstructor (
    ConstructorKey  INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    ConstructorID   INT           NOT NULL,         -- mã ở nguồn (constructors.constructorId)
    ConstructorName NVARCHAR(100) NOT NULL,         -- tên đội
    Nationality     NVARCHAR(50)  NULL              -- quốc tịch đội
);

-- 1.6 Chiều trạng thái kết thúc cuộc đua
CREATE TABLE DimStatus (
    StatusKey   INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    StatusID    INT          NOT NULL,              -- mã ở nguồn (status.statusId)
    StatusName  NVARCHAR(50) NOT NULL,              -- trạng thái gốc, ví dụ 'Engine'
    StatusGroup NVARCHAR(30) NOT NULL               -- nhóm: Hoàn thành / Hoàn thành (bị bắt vòng) / Không hoàn thành
);
-- 1.7 Chiều mùa giải: CHIỀU THU GỌN (shrunken dimension) của thời gian/chặng đua, dùng cho bảng tổng hợp theo mùa.
--     SeasonKey = năm (khoá có nghĩa, giống DateKey). RaceCount thay đổi khi mùa có thêm chặng → SCD loại 1.
--     Không giữ SprintCount: số chặng Sprint tính được từ FactRaceWeekend khi cần.
CREATE TABLE DimSeason (
    SeasonKey   INT          NOT NULL PRIMARY KEY,  -- năm, ví dụ 2024
    Decade      NVARCHAR(10) NOT NULL,              -- thập kỷ, ví dụ '2020s'
    RaceCount   TINYINT      NOT NULL               -- số chặng Grand Prix trong mùa (đã có trong nguồn)
);

-- Dòng đặc biệt (Kimball: không để khoá ngoại NULL trong bảng sự kiện, dùng dòng "không xác định")
--   DateKey = -1     : ngày không xác định / mốc chưa diễn ra (ví dụ ngày phân hạng trước 2021 không có ở nguồn)
--   StatusID = -1    : chưa có kết quả đua chính (cuối tuần đua đang diễn ra)
INSERT INTO DimDate (DateKey, FullDate, [Month], [Year], Decade)
VALUES (-1, '1900-01-01', 1, 1900, N'Không rõ');
SET IDENTITY_INSERT DimStatus ON;
INSERT INTO DimStatus (StatusKey, StatusID, StatusName, StatusGroup) VALUES (-1, -1, N'Chưa có kết quả', N'Chưa đua chính');
SET IDENTITY_INSERT DimStatus OFF;

-- Chỉ mục duy nhất trên mã gốc: SSIS tra cứu (Lookup) và cập nhật theo mã gốc
CREATE UNIQUE INDEX UX_DimRace_RaceID               ON DimRace (RaceID);
CREATE UNIQUE INDEX UX_DimCircuit_CircuitID         ON DimCircuit (CircuitID);
CREATE UNIQUE INDEX UX_DimConstructor_ConstructorID ON DimConstructor (ConstructorID);
CREATE UNIQUE INDEX UX_DimStatus_StatusID           ON DimStatus (StatusID);
GO

/* =====================================================================
   PHẦN 2. CÁC BẢNG SỰ KIỆN (FACT)
   - Mỗi bảng sự kiện gồm: các khoá ngoại trỏ tới bảng chiều + các độ đo (số).
   - HẠT (grain) của từng bảng ghi ở dòng chú thích phía trên.
   ===================================================================== */

-- 2.1 Kết quả đua. HẠT: 1 BẢN GHI KẾT QUẢ của nguồn (results.resultId).
--     Thường là 1 tay đua × 1 chặng, nhưng dữ liệu 1950–1978 có 85 cặp (chặng, tay đua) có nhiều bản ghi
--     (tay đua dùng chung/đổi xe trong cùng chặng) – vì vậy KHÔNG đặt ràng buộc duy nhất (RaceKey, DriverKey).
CREATE TABLE FactRaceResult (
    ResultID         INT          NOT NULL PRIMARY KEY,  -- mã kết quả ở nguồn (mỗi dòng một mã)
    DateKey          INT          NOT NULL REFERENCES DimDate(DateKey),
    RaceKey          INT          NOT NULL REFERENCES DimRace(RaceKey),
    CircuitKey       INT          NOT NULL REFERENCES DimCircuit(CircuitKey),
    DriverKey        INT          NOT NULL REFERENCES DimDriver(DriverKey),
    ConstructorKey   INT          NOT NULL REFERENCES DimConstructor(ConstructorKey),
    StatusKey        INT          NOT NULL REFERENCES DimStatus(StatusKey),
    CarNumber        INT          NULL,      -- số xe thực tế ở chặng này (results.number) – thuộc tính suy biến
    GridPosition     INT          NULL,      -- vị trí xuất phát; 0 = không có vị trí xuất phát (xem kèm StatusKey: không vượt phân hạng, xuất phát từ làn pit…)
    FinishPosition   INT          NULL,      -- vị trí về đích (NULL = không được xếp hạng)
    Points           DECIMAL(5,2) NOT NULL,  -- điểm giành được
    LapsCompleted    INT          NOT NULL,  -- số vòng đã chạy
    IsWin            TINYINT      NOT NULL CHECK (IsWin IN (0, 1)),       -- 1 nếu thắng chặng
    IsPodium         TINYINT      NOT NULL CHECK (IsPodium IN (0, 1)),    -- 1 nếu về trong top 3
    IsFinished       TINYINT      NOT NULL CHECK (IsFinished IN (0, 1))   -- 1 nếu được xếp hoàn thành (Finished hoặc +n Lap)
);

-- 2.2 Phân hạng. HẠT: 1 tay đua × 1 chặng. CHỈ NẠP TỪ 2003 (dữ liệu nguồn trước đó không đầy đủ)
CREATE TABLE FactQualifying (
    QualifyID      INT NOT NULL PRIMARY KEY,             -- mã phân hạng ở nguồn
    DateKey        INT NOT NULL REFERENCES DimDate(DateKey),
    RaceKey        INT NOT NULL REFERENCES DimRace(RaceKey),
    CircuitKey     INT NOT NULL REFERENCES DimCircuit(CircuitKey),
    DriverKey      INT NOT NULL REFERENCES DimDriver(DriverKey),
    ConstructorKey INT NOT NULL REFERENCES DimConstructor(ConstructorKey),
    QualiPosition  INT NOT NULL,             -- vị trí phân hạng
    Q1Ms           INT NULL,                 -- thời gian vòng Q1 (mili-giây)
    Q2Ms           INT NULL,                 -- thời gian vòng Q2
    Q3Ms           INT NULL,                 -- thời gian vòng Q3
    BestLapMs      INT NULL                  -- thời gian tốt nhất trong Q1, Q2, Q3
);

-- 2.3 Vào pit. HẠT: 1 lần vào pit (có từ năm 2011)
CREATE TABLE FactPitStop (
    DateKey        INT NOT NULL REFERENCES DimDate(DateKey),
    RaceKey        INT NOT NULL REFERENCES DimRace(RaceKey),
    CircuitKey     INT NOT NULL REFERENCES DimCircuit(CircuitKey),
    DriverKey      INT NOT NULL REFERENCES DimDriver(DriverKey),
    ConstructorKey INT NOT NULL REFERENCES DimConstructor(ConstructorKey),
    StopNumber     INT NOT NULL,             -- lần vào pit thứ mấy
    LapNumber      INT NOT NULL,             -- vào pit ở vòng nào
    DurationMs     INT NULL,                 -- thời gian đi qua làn pit (mili-giây)
    PRIMARY KEY (RaceKey, DriverKey, StopNumber)
);

-- 2.4 Bảng xếp hạng tay đua. HẠT: 1 tay đua × sau mỗi chặng
--     Đây là bảng "ảnh chụp định kỳ": điểm và số trận thắng là số LUỸ KẾ
--     tính đến chặng đó, nên KHÔNG được cộng dồn theo thời gian.
CREATE TABLE FactDriverStanding (
    DateKey        INT NOT NULL REFERENCES DimDate(DateKey),
    RaceKey        INT NOT NULL REFERENCES DimRace(RaceKey),
    DriverKey      INT NOT NULL REFERENCES DimDriver(DriverKey),
    StandingPosition INT          NOT NULL,  -- hạng hiện tại
    TotalPoints      DECIMAL(6,2) NOT NULL,  -- tổng điểm luỹ kế
    TotalWins        INT          NOT NULL,  -- tổng số trận thắng luỹ kế
    PRIMARY KEY (RaceKey, DriverKey)
);

-- 2.5 Cuối tuần đua của tay đua. Bảng ẢNH CHỤP TÍCH LUỸ (accumulating snapshot).
--     HẠT: 1 tay đua × 1 chặng (cuối tuần đua). Dòng được TẠO khi tay đua có mốc đầu tiên (thường là phân hạng)
--     và được CẬP NHẬT mỗi khi đạt thêm mốc: 1 Đã phân hạng → 2 Đã đua Sprint → 3 Đã đua chính → 4 Đã có bảng xếp hạng
--     (mốc nạp chỉ dời qua chặng đã đủ mốc 4, nên chặng còn dở luôn được đọc lại và cập nhật ở lần nạp sau).
--     Tích hợp 7 bảng nguồn (qualifying, sprint_results, results, pit_stops, lap_times đã tổng hợp, driver_standings, races) vào MỘT dòng.
--     Ba khoá ngày đóng vai trò khác nhau (role-playing) trên cùng DimDate; -1 = không xác định/chưa diễn ra.
--     Dữ liệu 1950–1978 có 85 cặp (chặng, tay đua) nhiều bản ghi kết quả: ở đây gộp về 1 dòng
--     (lấy bản ghi xếp hạng tốt nhất, cộng điểm các bản ghi; ResultRecords = số bản ghi đã gộp).
CREATE TABLE FactRaceWeekend (
    WeekendKey       INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    RaceKey          INT NOT NULL REFERENCES DimRace(RaceKey),
    CircuitKey       INT NOT NULL REFERENCES DimCircuit(CircuitKey),
    DriverKey        INT NOT NULL REFERENCES DimDriver(DriverKey),
    ConstructorKey   INT NOT NULL REFERENCES DimConstructor(ConstructorKey),
    StatusKey        INT NOT NULL REFERENCES DimStatus(StatusKey),     -- -1 khi chưa đua chính
    QualiDateKey     INT NOT NULL REFERENCES DimDate(DateKey),         -- mốc 1: ngày phân hạng (-1 nếu nguồn không có)
    SprintDateKey    INT NOT NULL REFERENCES DimDate(DateKey),         -- mốc 2: ngày đua Sprint (-1 nếu không có Sprint)
    RaceDateKey      INT NOT NULL REFERENCES DimDate(DateKey),         -- mốc 3: ngày đua chính
    QualiPosition    INT          NULL,      -- vị trí phân hạng
    QualiBestMs      INT          NULL,      -- thời gian phân hạng tốt nhất (mili-giây)
    SprintPosition   INT          NULL,      -- vị trí đua Sprint
    SprintPoints     DECIMAL(5,2) NULL,      -- điểm Sprint
    GridPosition     INT          NULL,      -- vị trí xuất phát đua chính
    FinishPosition   INT          NULL,      -- vị trí về đích đua chính
    RacePoints       DECIMAL(5,2) NULL,      -- điểm đua chính
    WeekendPoints    DECIMAL(6,2) NOT NULL,  -- điểm cả cuối tuần = Sprint + đua chính (cộng dồn được)
    LapsCompleted    INT          NULL,
    ResultRecords    TINYINT      NOT NULL,  -- số bản ghi kết quả đã gộp (0 nếu chưa đua chính)
    PitStopCount     INT          NULL,      -- số lần vào pit (có từ 2011)
    PitTotalMs       INT          NULL,      -- tổng thời gian qua làn pit
    LapCount         INT          NULL,      -- số vòng có ghi thời gian (lap_times, có từ 1996)
    BestLapMs        INT          NULL,      -- vòng nhanh nhất của tay đua ở chặng (mili-giây)
    TotalLapMs       INT          NULL,      -- tổng thời gian các vòng (để tính thời gian vòng trung bình)
    StandingPosition INT          NULL,      -- mốc 4: hạng trên bảng xếp hạng sau chặng
    StandingPoints   DECIMAL(6,2) NULL,      -- điểm luỹ kế sau chặng (KHÔNG cộng dồn)
    PositionsGained  INT          NULL,      -- số bậc cải thiện = vị trí xuất phát - vị trí về đích
    MilestoneLevel   TINYINT      NOT NULL CHECK (MilestoneLevel BETWEEN 1 AND 4),
    CurrentStage     NVARCHAR(30) NOT NULL,  -- tên mốc hiện tại
    InsertedAt       DATETIME2    NOT NULL DEFAULT SYSDATETIME(),   -- lúc tạo dòng
    UpdatedAt        DATETIME2    NULL,                             -- lần cập nhật gần nhất (NULL = chưa cập nhật)
    CONSTRAINT UX_FactRaceWeekend UNIQUE (RaceKey, DriverKey)
);

-- 2.6 Tay đua theo mùa. Bảng SỰ KIỆN TỔNG HỢP (aggregate fact) tính sẵn từ FactRaceWeekend và FactDriverStanding.
--     HẠT: 1 tay đua × 1 mùa. Mỗi lần nạp, các mùa có dữ liệu mới được TÍNH LẠI (xoá rồi thêm).
--     DriverKey là phiên bản hiện hành của tay đua tại lúc tổng hợp.
CREATE TABLE FactDriverSeason (
    SeasonKey        INT          NOT NULL REFERENCES DimSeason(SeasonKey),
    DriverKey        INT          NOT NULL REFERENCES DimDriver(DriverKey),
    Entries          INT          NOT NULL,  -- số chặng có tên (đăng ký)
    Starts           INT          NOT NULL,  -- số chặng thực sự xuất phát
    Wins             INT          NOT NULL,
    Podiums          INT          NOT NULL,
    Poles            INT          NOT NULL,  -- số pole: phân hạng thứ nhất; chặng không có dữ liệu phân hạng (phần lớn trước 2003) dùng xuất phát số 1
    DNFs             INT          NOT NULL,  -- số lần bỏ cuộc khi đang đua
    GPPoints         DECIMAL(7,2) NOT NULL,  -- điểm đua chính
    SprintPoints     DECIMAL(7,2) NOT NULL,  -- điểm Sprint
    TotalPoints      DECIMAL(7,2) NOT NULL,  -- = GPPoints + SprintPoints
    OfficialPoints   DECIMAL(7,2) NULL,      -- điểm chính thức cuối mùa (từ bảng xếp hạng)
    OfficialPosition INT          NULL,      -- hạng chung cuộc
    IsPointsMatched  TINYINT      NULL CHECK (IsPointsMatched IN (0, 1)),  -- 1 nếu TotalPoints = OfficialPoints
    AvgGrid          DECIMAL(5,2) NULL,
    AvgFinish        DECIMAL(5,2) NULL,
    BestFinish       INT          NULL,
    PositionsGained  INT          NULL,
    InsertedAt       DATETIME2    NOT NULL DEFAULT SYSDATETIME(),
    PRIMARY KEY (SeasonKey, DriverKey)
);
GO

/* =====================================================================
   PHẦN 3. BẢNG ĐIỀU KHIỂN VÀ NHẬT KÝ ETL (phục vụ NẠP TĂNG DẦN)
   - ETL_Control: lưu "mốc" (watermark) = ngày của chặng đua mới nhất đã nạp.
     Lần chạy sau, SSIS chỉ trích xuất các chặng có ngày > mốc này (phát hiện dữ liệu mới).
   - ETL_Log: mỗi lần chạy ghi lại số dòng mới nạp của từng bảng sự kiện.
   ===================================================================== */
CREATE TABLE ETL_Control (
    ID           INT      NOT NULL PRIMARY KEY,
    LastRaceDate DATE     NOT NULL,          -- mốc: chặng mới nhất đã nạp vào kho
    LastRunTime  DATETIME2 NULL,
    CurrentRunStart DATETIME2 NULL            -- lúc bắt đầu lần nạp đang chạy (để đếm dòng được cập nhật)
);
INSERT INTO ETL_Control (ID, LastRaceDate) VALUES (1, '1900-01-01');   -- chưa nạp gì

CREATE TABLE ETL_Log (
    LogID       INT IDENTITY(1,1) PRIMARY KEY,
    RunTime     DATETIME2    NOT NULL DEFAULT SYSDATETIME(),
    TableName   NVARCHAR(50) NOT NULL,
    RowsLoaded  INT          NOT NULL,       -- số dòng THỰC SỰ được thêm = tổng sau - tổng trước (dòng trùng bị loại không tính)
    RowsUpdated INT          NULL,           -- số dòng có sẵn được cập nhật (FactRaceWeekend) / được tính lại (FactDriverSeason)
    TotalRows   INT          NOT NULL,       -- tổng số dòng của bảng sau khi nạp
    FromDate    DATE         NULL,           -- mốc cũ
    ToDate      DATE         NULL            -- mốc mới
);
-- Bảng phụ: gói 3 đếm số dòng mỗi bảng sự kiện TRƯỚC khi nạp (RowsBefore) và số dòng đọc từ Stage (RowsRead)
CREATE TABLE ETL_RowCount (
    TableName   NVARCHAR(50) NOT NULL PRIMARY KEY,
    RowsBefore  INT          NOT NULL,
    RowsRead    INT          NULL
);
GO

PRINT N'Đã tạo xong kho F1_DWH: 7 bảng chiều, 6 bảng sự kiện, 3 bảng điều khiển ETL.';

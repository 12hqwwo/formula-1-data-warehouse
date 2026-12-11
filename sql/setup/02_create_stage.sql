/* =====================================================================
   BƯỚC 2 – TẠO CƠ SỞ DỮ LIỆU TRUNG GIAN (STAGING) F1_STAGE
   ---------------------------------------------------------------------
   Vùng Stage là nơi SSIS đặt dữ liệu đã TRÍCH XUẤT và LÀM SẠCH từ nguồn,
   trước khi nạp vào kho. Lợi ích:
     - Tách việc đọc nguồn (Extract) khỏi việc nạp kho (Load): nguồn chỉ bị
       đọc một lần, lỗi ở bước nạp kho không phải đọc lại nguồn.
     - Làm sạch, chuẩn hoá dữ liệu ở một chỗ riêng, không đụng vào kho.
   Các bảng stg_* bị XOÁ SẠCH (TRUNCATE) mỗi lần chạy ETL.
   Các bảng stg_ của bảng sự kiện chỉ chứa CHẶNG ĐUA MỚI (nạp tăng dần).
   Stage chỉ có những cột đã được CHỌN LỌC (xem mục "Chọn lọc dữ liệu" trong báo cáo):
   không lấy url, mã viết tắt, ngày sinh, thành phố, toạ độ, giờ tập chạy, chuỗi thời gian trùng lặp; lap_times được tổng hợp lên
   hạt tay đua × chặng; qualifying chỉ lấy từ 2003.
   ===================================================================== */
USE master;
GO
IF DB_ID('F1_STAGE') IS NOT NULL
BEGIN
    ALTER DATABASE F1_STAGE SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE F1_STAGE;
END
GO
CREATE DATABASE F1_STAGE;
GO
ALTER DATABASE F1_STAGE SET RECOVERY SIMPLE;
GO
USE F1_STAGE;
GO

/* ---------- Stage cho các bảng chiều ---------- */
CREATE TABLE stg_Date (
    DateKey INT NOT NULL, FullDate DATE NOT NULL, [Month] TINYINT NOT NULL,
    [Year] SMALLINT NOT NULL, Decade NVARCHAR(10) NOT NULL);   -- chỉ các ngày có sự kiện

CREATE TABLE stg_Race (
    RaceID INT NOT NULL, RaceName NVARCHAR(100) NULL, Season SMALLINT NULL, [Round] TINYINT NULL,
    CircuitID INT NULL, RaceDate DATE NULL,
    QualiDate DATE NULL, SprintDate DATE NULL);   -- ngày phân hạng, ngày đua nước rút (nguồn chỉ có từ 2021)

CREATE TABLE stg_Circuit (
    CircuitID INT NOT NULL, CircuitName NVARCHAR(100) NULL, Country NVARCHAR(50) NULL);

CREATE TABLE stg_Driver (
    DriverID INT NOT NULL, DriverNumber INT NULL, FullName NVARCHAR(101) NULL,
    Nationality NVARCHAR(50) NULL);

CREATE TABLE stg_Constructor (
    ConstructorID INT NOT NULL, ConstructorName NVARCHAR(100) NULL, Nationality NVARCHAR(50) NULL);

CREATE TABLE stg_Status (
    StatusID INT NOT NULL, StatusName NVARCHAR(50) NULL, StatusGroup NVARCHAR(30) NULL);

/* ---------- Stage cho các bảng sự kiện (chỉ chặng mới) ---------- */
CREATE TABLE stg_Result (
    ResultID INT NOT NULL, RaceID INT NOT NULL, CircuitID INT NOT NULL, RaceDate DATE NOT NULL,
    DriverID INT NOT NULL, ConstructorID INT NOT NULL, StatusID INT NOT NULL, CarNumber INT NULL,
    GridPosition INT NULL, FinishPosition INT NULL, Points DECIMAL(5,2) NULL, LapsCompleted INT NULL);

CREATE TABLE stg_Qualifying (
    QualifyID INT NOT NULL, RaceID INT NOT NULL, CircuitID INT NOT NULL, RaceDate DATE NOT NULL,
    DriverID INT NOT NULL, ConstructorID INT NOT NULL, QualiPosition INT NULL,
    Q1Ms INT NULL, Q2Ms INT NULL, Q3Ms INT NULL);

CREATE TABLE stg_LapSummary (                  -- lap_times đã TỔNG HỢP khi trích xuất: 1 dòng / tay đua / chặng
    RaceID INT NOT NULL, RaceDate DATE NOT NULL, DriverID INT NOT NULL,
    LapCount INT NULL, BestLapMs INT NULL, TotalLapMs INT NULL);

CREATE TABLE stg_PitStop (
    RaceID INT NOT NULL, CircuitID INT NOT NULL, RaceDate DATE NOT NULL, DriverID INT NOT NULL,
    ConstructorID INT NOT NULL, StopNumber INT NOT NULL, LapNumber INT NULL, DurationMs INT NULL);

CREATE TABLE stg_SprintResult (                -- đua nước rút (Sprint), có từ 2021
    SprintResultID INT NOT NULL, RaceID INT NOT NULL, RaceDate DATE NOT NULL, DriverID INT NOT NULL,
    ConstructorID INT NOT NULL, StatusID INT NOT NULL, SprintPosition INT NULL, SprintPoints DECIMAL(5,2) NULL);

CREATE TABLE stg_DriverStanding (
    DriverStandingID INT NOT NULL, RaceID INT NOT NULL, RaceDate DATE NOT NULL, DriverID INT NOT NULL,
    StandingPosition INT NULL, TotalPoints DECIMAL(6,2) NULL, TotalWins INT NULL);
GO
/* =====================================================================
   HÀM ĐỔI THỜI GIAN (dùng khi trích xuất vào Stage)
   Nguồn ghi thời gian vòng dạng chuỗi '1:27.452' (phút:giây.phần nghìn).
   Hàm này đổi sang số mili-giây (87452) để có thể so sánh, tính trung bình.
   ===================================================================== */
CREATE FUNCTION dbo.fn_DoiThoiGianSangMs (@chuoi NVARCHAR(20))
RETURNS INT
AS
BEGIN
    RETURN CASE
        -- chuỗi rỗng → không có giá trị
        WHEN @chuoi IS NULL OR @chuoi = N'' THEN NULL
        -- chỉ có giây, ví dụ '58.123' → 58123
        WHEN CHARINDEX(N':', @chuoi) = 0
            THEN CAST(TRY_CONVERT(DECIMAL(10,3), @chuoi) * 1000 AS INT)
        -- có phút, ví dụ '1:27.452' → (1×60 + 27,452) × 1000 = 87452
        ELSE CAST( ( TRY_CONVERT(INT, LEFT(@chuoi, CHARINDEX(N':', @chuoi) - 1)) * 60
                   + TRY_CONVERT(DECIMAL(10,3), SUBSTRING(@chuoi, CHARINDEX(N':', @chuoi) + 1, 20)) )
                   * 1000 AS INT)
    END;
END;
GO

PRINT N'Đã tạo F1_STAGE: 6 bảng stage chiều, 6 bảng stage sự kiện.';

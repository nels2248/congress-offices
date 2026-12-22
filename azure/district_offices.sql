-- District offices for the Congress web app. Run once in your Azure SQL database.
-- The Function bulk-loads the *_Stage tables, then calls the two MERGE procs in one transaction.

-------------------------------------------------------------------------------
-- Tables
-------------------------------------------------------------------------------
create table dbo.LegislatorCurrent (
    BioguideId   varchar(10)   not null primary key,
    FullName     nvarchar(150) not null,
    Party        nvarchar(30)  null,
    Chamber      varchar(10)   not null,
    State        char(2)       null,
    District     int           null,       -- null for senators, 0 for at-large
    WebsiteUrl   nvarchar(300) null,
    UpdatedAt    datetime2(0)  not null default sysutcdatetime()
);

create table dbo.LegislatorCurrent_Stage (
    BioguideId varchar(10), FullName nvarchar(150), Party nvarchar(30), Chamber varchar(10),
    State char(2), District int, WebsiteUrl nvarchar(300)
);

create table dbo.DistrictOffice (
    OfficeId     varchar(100)  not null primary key,   -- e.g. A000055-cullman
    BioguideId   varchar(10)   not null,
    Address      nvarchar(200) null,
    Suite        nvarchar(100) null,
    Building     nvarchar(150) null,
    City         nvarchar(100) null,
    State        char(2)       null,
    Zip          varchar(10)   null,
    Phone        varchar(30)   null,
    Fax          varchar(30)   null,
    Latitude     decimal(9,6)  null,
    Longitude    decimal(9,6)  null,
    UpdatedAt    datetime2(0)  not null default sysutcdatetime()
);
create index IX_DistrictOffice_Bioguide on dbo.DistrictOffice (BioguideId);

create table dbo.DistrictOffice_Stage (
    OfficeId varchar(100), BioguideId varchar(10), Address nvarchar(200), Suite nvarchar(100),
    Building nvarchar(150), City nvarchar(100), State char(2), Zip varchar(10),
    Phone varchar(30), Fax varchar(30), Latitude decimal(9,6), Longitude decimal(9,6)
);
go

-------------------------------------------------------------------------------
-- Load procs (called by the Function)
-------------------------------------------------------------------------------
create or alter procedure dbo.usp_MergeLegislatorCurrent
as
begin
    set nocount on;
    merge dbo.LegislatorCurrent as t
    using dbo.LegislatorCurrent_Stage as s
       on t.BioguideId = s.BioguideId
    when matched and (   isnull(t.FullName, '')  <> isnull(s.FullName, '')
                      or isnull(t.Party, '')     <> isnull(s.Party, '')
                      or isnull(t.Chamber, '')   <> isnull(s.Chamber, '')
                      or isnull(t.State, '')     <> isnull(s.State, '')
                      or isnull(t.District, -1)  <> isnull(s.District, -1)
                      or isnull(t.WebsiteUrl,'') <> isnull(s.WebsiteUrl, ''))
        then update set FullName = s.FullName, Party = s.Party, Chamber = s.Chamber, State = s.State,
                        District = s.District, WebsiteUrl = s.WebsiteUrl, UpdatedAt = sysutcdatetime()
    when not matched by target
        then insert (BioguideId, FullName, Party, Chamber, State, District, WebsiteUrl)
             values (s.BioguideId, s.FullName, s.Party, s.Chamber, s.State, s.District, s.WebsiteUrl)
    when not matched by source
        then delete;                      -- left office: drop from the current list
end
go

create or alter procedure dbo.usp_MergeDistrictOffice
as
begin
    set nocount on;
    merge dbo.DistrictOffice as t
    using dbo.DistrictOffice_Stage as s
       on t.OfficeId = s.OfficeId
    when matched and (   isnull(t.Address, '')  <> isnull(s.Address, '')
                      or isnull(t.Suite, '')    <> isnull(s.Suite, '')
                      or isnull(t.Building, '') <> isnull(s.Building, '')
                      or isnull(t.City, '')     <> isnull(s.City, '')
                      or isnull(t.Zip, '')      <> isnull(s.Zip, '')
                      or isnull(t.Phone, '')    <> isnull(s.Phone, '')
                      or isnull(t.Fax, '')      <> isnull(s.Fax, '')
                      or isnull(t.Latitude, 0)  <> isnull(s.Latitude, 0)
                      or isnull(t.Longitude, 0) <> isnull(s.Longitude, 0))
        then update set Address = s.Address, Suite = s.Suite, Building = s.Building, City = s.City,
                        State = s.State, Zip = s.Zip, Phone = s.Phone, Fax = s.Fax,
                        Latitude = s.Latitude, Longitude = s.Longitude, UpdatedAt = sysutcdatetime()
    when not matched by target
        then insert (OfficeId, BioguideId, Address, Suite, Building, City, State, Zip, Phone, Fax, Latitude, Longitude)
             values (s.OfficeId, s.BioguideId, s.Address, s.Suite, s.Building, s.City, s.State, s.Zip,
                     s.Phone, s.Fax, s.Latitude, s.Longitude)
    when not matched by source
        then delete;                      -- office closed
end
go

-------------------------------------------------------------------------------
-- Read proc (called by the web app's Map page)
-------------------------------------------------------------------------------
create or alter procedure dbo.usp_GetDistrictOffices
    @State char(2) = null
as
begin
    set nocount on;
    select  o.OfficeId, o.BioguideId, l.FullName, l.Party, l.Chamber, l.State, l.District,
            o.Address, o.Suite, o.Building, o.City, o.Zip, o.Phone,
            o.Latitude, o.Longitude
    from    dbo.DistrictOffice o
    join    dbo.LegislatorCurrent l on l.BioguideId = o.BioguideId
    where   o.Latitude is not null
      and   (@State is null or o.State = @State)
    order by l.State, l.FullName, o.City;
end
go

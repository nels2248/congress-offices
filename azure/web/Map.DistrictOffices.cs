// Add to your existing Pages/Map.cshtml.cs.
// The page calls this with fetch('?handler=DistrictOffices'), and it returns JSON from dbo.usp_GetDistrictOffices.
//
// NuGet: Microsoft.Data.SqlClient
// appsettings.json: "ConnectionStrings": { "CongressDb": "..." }  (rename below to match yours)

using System.Data;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using Microsoft.Data.SqlClient;

public record DistrictOfficeDto(
    string OfficeId, string BioguideId, string FullName, string? Party, string Chamber,
    string? State, int? District, string? Address, string? Suite, string? Building,
    string? City, string? Zip, string? Phone, decimal Latitude, decimal Longitude);

public class MapModel : PageModel
{
    private readonly IConfiguration _config;
    public MapModel(IConfiguration config) => _config = config;

    public void OnGet() { }

    // GET /Map?handler=DistrictOffices        all offices
    // GET /Map?handler=DistrictOffices&state=MN
    public async Task<JsonResult> OnGetDistrictOfficesAsync(string? state)
    {
        var list = new List<DistrictOfficeDto>();
        await using var conn = new SqlConnection(_config.GetConnectionString("CongressDb"));
        await using var cmd = new SqlCommand("dbo.usp_GetDistrictOffices", conn) { CommandType = CommandType.StoredProcedure };
        cmd.Parameters.Add("@State", SqlDbType.Char, 2).Value = (object?)state ?? DBNull.Value;
        await conn.OpenAsync();
        await using var r = await cmd.ExecuteReaderAsync();
        string? S(string col) => r[col] is DBNull ? null : (string)r[col];
        while (await r.ReadAsync())
        {
            list.Add(new DistrictOfficeDto(
                (string)r["OfficeId"], (string)r["BioguideId"], (string)r["FullName"], S("Party"), (string)r["Chamber"],
                S("State"), r["District"] is DBNull ? null : (int)r["District"], S("Address"), S("Suite"), S("Building"),
                S("City"), S("Zip"), S("Phone"), (decimal)r["Latitude"], (decimal)r["Longitude"]));
        }
        Response.Headers.CacheControl = "public, max-age=3600";   // data only changes nightly
        return new JsonResult(list);
    }
}

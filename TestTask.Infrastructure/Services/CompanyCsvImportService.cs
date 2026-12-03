
using Microsoft.EntityFrameworkCore;
using TestTask.Core.Entities;
using TestTask.Infrastructure.Data;
using System.Text;

namespace TestTask.Infrastructure.Services;

public class CompanyCsvImportService
{
    private readonly ApplicationDbContext _dbContext;

    public CompanyCsvImportService(ApplicationDbContext dbContext)
    {
        _dbContext = dbContext;
    }

    public async Task<CompanyImportResult> ImportAsync(
        string filePath,
        CancellationToken cancellationToken = default)
    {
        if (!File.Exists(filePath))
        {
            throw new FileNotFoundException(
                $"CSV file not found: {filePath}");
        }

        var lines = await File.ReadAllLinesAsync(
            filePath,
            cancellationToken);

        if (lines.Length < 2)
        {
            return new CompanyImportResult();
        }

        var headers = ParseCsvLine(lines[0])
            .Select((header, index) => new
            {
                Name = header.Trim(),
                Index = index
            })
            .ToDictionary(
                x => x.Name,
                x => x.Index,
                StringComparer.OrdinalIgnoreCase);

        if (!headers.ContainsKey("Company Name") ||
            !headers.ContainsKey("Website"))
        {
            throw new InvalidDataException(
                "CSV must contain 'Company Name' and 'Website' columns.");
        }

        var added = 0;
        var updated = 0;

        foreach (var line in lines.Skip(1))
        {
            cancellationToken.ThrowIfCancellationRequested();

            if (string.IsNullOrWhiteSpace(line))
            {
                continue;
            }

            var values = ParseCsvLine(line);

            string? GetValue(string columnName)
            {
                if (!headers.TryGetValue(columnName, out var index) ||
                    index >= values.Count)
                {
                    return null;
                }

                return string.IsNullOrWhiteSpace(values[index])
                    ? null
                    : values[index].Trim();
            }

            var name = GetValue("Company Name");
            var website = NormalizeWebsite(GetValue("Website"));

            if (string.IsNullOrWhiteSpace(name))
            {
                continue;
            }

            Company? company = null;

            if (website != null)
            {
                company = await _dbContext.Companies
                    .FirstOrDefaultAsync(
                        c => c.Website == website,
                        cancellationToken);
            }

            company ??= await _dbContext.Companies
                .FirstOrDefaultAsync(
                    c => c.Name == name &&
                         (website == null || c.Website == null),
                    cancellationToken);

            if (company == null)
            {
                company = new Company
                {
                    Id = Guid.NewGuid(),
                    Name = name,
                    CreatedAt = DateTime.UtcNow
                };

                await _dbContext.Companies.AddAsync(
                    company,
                    cancellationToken);

                added++;
            }
            else
            {
                updated++;
            }

            company.Name = name;
            company.Language = GetValue("Language") ?? company.Language;
            company.Country = GetValue("Country") ?? company.Country;
            company.Postcode = GetValue("Postcode") ?? company.Postcode;
            company.City = GetValue("City") ?? company.City;
            company.Street = GetValue("Street") ?? company.Street;
            company.HouseNo = GetValue("HouseNo") ?? company.HouseNo;
            company.Website = website ?? company.Website;
            company.UpdatedAt = DateTime.UtcNow;
        }

        await _dbContext.SaveChangesAsync(cancellationToken);

        return new CompanyImportResult
        {
            Added = added,
            Updated = updated
        };
    }

    private static string? NormalizeWebsite(string? website)
    {
        if (string.IsNullOrWhiteSpace(website))
        {
            return null;
        }

        return website.Trim().TrimEnd('/');
    }

    private static List<string> ParseCsvLine(string line)
    {
        var values = new List<string>();
        var currentValue = new StringBuilder();
        var insideQuotes = false;

        for (var i = 0; i < line.Length; i++)
        {
            var character = line[i];

            if (character == '"')
            {
                if (insideQuotes &&
                    i + 1 < line.Length &&
                    line[i + 1] == '"')
                {
                    currentValue.Append('"');
                    i++;
                }
                else
                {
                    insideQuotes = !insideQuotes;
                }
            }
            else if (character == ';' && !insideQuotes)
            {
                values.Add(currentValue.ToString());
                currentValue.Clear();
            }
            else
            {
                currentValue.Append(character);
            }
        }

        if (insideQuotes)
        {
            throw new InvalidDataException(
                "CSV contains an unclosed quoted field.");
        }

        values.Add(currentValue.ToString());

        return values;
    }
}

public class CompanyImportResult
{
    public int Added { get; set; }

    public int Updated { get; set; }

    public int Total => Added + Updated;
}

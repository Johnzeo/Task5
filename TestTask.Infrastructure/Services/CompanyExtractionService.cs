
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Logging;
using TestTask.Core.Entities;
using TestTask.Infrastructure.Data;

namespace TestTask.Infrastructure.Services;

public class CompanyExtractionService
{
    private readonly ApplicationDbContext _dbContext;
    private readonly ImpressumContentReader _contentReader;
    private readonly DeepSeekService _deepSeekService;
    private readonly AddressParserService _addressParser;
    private readonly ILogger<CompanyExtractionService> _logger;

    public CompanyExtractionService(
        ApplicationDbContext dbContext,
        ImpressumContentReader contentReader,
        DeepSeekService deepSeekService,
        AddressParserService addressParser,
        ILogger<CompanyExtractionService> logger)
    {
        _dbContext = dbContext;
        _contentReader = contentReader;
        _deepSeekService = deepSeekService;
        _addressParser = addressParser;
        _logger = logger;
    }

    public async Task<CompanyExtractionResult> ExtractAsync(
        CancellationToken cancellationToken = default)
    {
        var companies = await _dbContext.Companies
            .Where(c =>
                c.Status == null &&
                c.ImpressumUrl != null &&
                c.RawJson == null)
            .OrderBy(c => c.CreatedAt)
            .ToListAsync(cancellationToken);

        return await ExtractCompaniesAsync(
            companies,
            cancellationToken);
    }

    public async Task<CompanyExtractionResult> ExtractSelectedAsync(
        IEnumerable<Guid> companyIds,
        CancellationToken cancellationToken = default)
    {
        var ids = companyIds.Distinct().ToList();

        var companies = await _dbContext.Companies
            .Where(c =>
                ids.Contains(c.Id) &&
                c.ImpressumUrl != null)
            .OrderBy(c => c.Id)
            .ToListAsync(cancellationToken);

        return await ExtractCompaniesAsync(
            companies,
            cancellationToken);
    }

    private async Task<CompanyExtractionResult> ExtractCompaniesAsync(
        List<Company> companies,
        CancellationToken cancellationToken)
    {
        var result = new CompanyExtractionResult
        {
            Total = companies.Count
        };

        foreach (var company in companies)
        {
            cancellationToken.ThrowIfCancellationRequested();

            await ExtractCompanyAsync(
                company,
                result,
                cancellationToken);
        }

        return result;
    }

    private async Task ExtractCompanyAsync(
        Company company,
        CompanyExtractionResult result,
        CancellationToken cancellationToken)
    {
        try
        {
            _logger.LogInformation(
                "Extracting company data: {CompanyName}",
                company.Name);

            var impressumText = await _contentReader.ReadAsync(
                company.ImpressumUrl,
                cancellationToken);

            if (string.IsNullOrWhiteSpace(impressumText))
            {
                company.Status = 2;
                company.UpdatedAt = DateTime.UtcNow;

                result.ParsingFailed++;

                await _dbContext.SaveChangesAsync(cancellationToken);
                return;
            }

            var extractedData =
                await _deepSeekService.ExtractCompanyDataAsync(
                    impressumText,
                    cancellationToken);

            var parsedAddress = _addressParser.Parse(
                extractedData.PostalAddress);

            company.LegalName = Clean(extractedData.LegalName);
            company.PostalAddress = Clean(extractedData.PostalAddress);

            company.Street = FirstNotEmpty(
                extractedData.Street,
                parsedAddress.Street);

            company.HouseNo = FirstNotEmpty(
                extractedData.HouseNo,
                parsedAddress.HouseNo);

            company.Postcode = FirstNotEmpty(
                extractedData.Postcode,
                parsedAddress.Postcode);

            company.City = FirstNotEmpty(
                extractedData.City,
                parsedAddress.City);

            company.Country = FirstNotEmpty(
                extractedData.Country,
                parsedAddress.Country);

            company.Handelsregister = Clean(extractedData.Handelsregister);
            company.VatNumber = Clean(extractedData.VatNumber);
            company.Phone = Clean(extractedData.Phone);
            company.Email = Clean(extractedData.Email);
            company.ResponsiblePerson = Clean(extractedData.ResponsiblePerson);
            company.RawJson = Clean(extractedData.RawJson);

            if (!HasExtractedData(company))
            {
                company.Status = 2;
                result.ParsingFailed++;

                _logger.LogWarning(
                    "No company data extracted for {CompanyName}",
                    company.Name);
            }
            else
            {
                var missingAddressFields = new List<string>();

                if (string.IsNullOrWhiteSpace(company.Postcode))
                    missingAddressFields.Add(nameof(company.Postcode));

                if (string.IsNullOrWhiteSpace(company.City))
                    missingAddressFields.Add(nameof(company.City));

                if (string.IsNullOrWhiteSpace(company.Street))
                    missingAddressFields.Add(nameof(company.Street));

                if (string.IsNullOrWhiteSpace(company.HouseNo))
                    missingAddressFields.Add(nameof(company.HouseNo));

                if (missingAddressFields.Count > 0)
                {
                    company.Status = 3;
                    result.AddressIncomplete++;

                    _logger.LogWarning(
                        "Address incomplete for {CompanyName}. Missing fields: {MissingFields}",
                        company.Name,
                        string.Join(", ", missingAddressFields));
                }
                else
                {
                    company.Status = 0;
                    result.Success++;
                }
            }

            company.UpdatedAt = DateTime.UtcNow;

            await _dbContext.SaveChangesAsync(cancellationToken);

            _logger.LogInformation(
                "Company extraction completed: {CompanyName}. Status: {Status}",
                company.Name,
                company.Status);
        }
        catch (OperationCanceledException)
            when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch (DeepSeekResponseParsingException ex)
        {
            _logger.LogError(
                ex,
                "DeepSeek response parsing failed for company {CompanyName}",
                company.Name);

            company.Status = 2;
            company.UpdatedAt = DateTime.UtcNow;

            result.ParsingFailed++;

            await _dbContext.SaveChangesAsync(cancellationToken);
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "Failed to extract company data: {CompanyName}",
                company.Name);

            company.Status = 4;
            company.UpdatedAt = DateTime.UtcNow;

            result.Errors++;

            await _dbContext.SaveChangesAsync(cancellationToken);
        }
    }

    private static bool HasExtractedData(Company company)
    {
        return !string.IsNullOrWhiteSpace(company.LegalName) ||
               !string.IsNullOrWhiteSpace(company.PostalAddress) ||
               !string.IsNullOrWhiteSpace(company.Street) ||
               !string.IsNullOrWhiteSpace(company.HouseNo) ||
               !string.IsNullOrWhiteSpace(company.Postcode) ||
               !string.IsNullOrWhiteSpace(company.City) ||
               !string.IsNullOrWhiteSpace(company.Country) ||
               !string.IsNullOrWhiteSpace(company.Handelsregister) ||
               !string.IsNullOrWhiteSpace(company.VatNumber) ||
               !string.IsNullOrWhiteSpace(company.Phone) ||
               !string.IsNullOrWhiteSpace(company.Email) ||
               !string.IsNullOrWhiteSpace(company.ResponsiblePerson);
    }

    private static string? FirstNotEmpty(
        string? primary,
        string? fallback)
    {
        return !string.IsNullOrWhiteSpace(primary)
            ? primary.Trim()
            : Clean(fallback);
    }

    private static string? Clean(string? value)
    {
        return string.IsNullOrWhiteSpace(value)
            ? null
            : value.Trim();
    }
}

public class CompanyExtractionResult
{
    public int Total { get; set; }
    public int Success { get; set; }
    public int AddressIncomplete { get; set; }
    public int ParsingFailed { get; set; }
    public int Errors { get; set; }
}

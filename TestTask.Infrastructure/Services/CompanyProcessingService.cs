
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Logging;
using TestTask.Infrastructure.Data;

namespace TestTask.Infrastructure.Services;

public class CompanyProcessingService
{
    private readonly ApplicationDbContext _dbContext;
    private readonly ImpressumFinderService _impressumFinder;
    private readonly ILogger<CompanyProcessingService> _logger;

    public CompanyProcessingService(
        ApplicationDbContext dbContext,
        ImpressumFinderService impressumFinder,
        ILogger<CompanyProcessingService> logger)
    {
        _dbContext = dbContext;
        _impressumFinder = impressumFinder;
        _logger = logger;
    }

    public async Task<CompanyProcessingResult> ProcessAsync(
        CancellationToken cancellationToken = default)
    {
        var companies = await _dbContext.Companies
            .Where(c =>
                c.Status == null &&
                c.ImpressumUrl == null)
            .OrderBy(c => c.CreatedAt)
            .ToListAsync(cancellationToken);

        return await ProcessCompaniesAsync(
            companies,
            cancellationToken);
    }

    public async Task<CompanyProcessingResult> ProcessSelectedAsync(
        IEnumerable<Guid> companyIds,
        CancellationToken cancellationToken = default)
    {
        var ids = companyIds.Distinct().ToList();

        var companies = await _dbContext.Companies
            .Where(c =>
                ids.Contains(c.Id) &&
                c.ImpressumUrl == null)
            .OrderBy(c => c.Id)
            .ToListAsync(cancellationToken);

        return await ProcessCompaniesAsync(
            companies,
            cancellationToken);
    }

    private async Task<CompanyProcessingResult> ProcessCompaniesAsync(
        List<TestTask.Core.Entities.Company> companies,
        CancellationToken cancellationToken)
    {
        var result = new CompanyProcessingResult
        {
            Total = companies.Count
        };

        foreach (var company in companies)
        {
            cancellationToken.ThrowIfCancellationRequested();

            await ProcessCompanyAsync(
                company,
                result,
                cancellationToken);
        }

        return result;
    }

    private async Task ProcessCompanyAsync(
        TestTask.Core.Entities.Company company,
        CompanyProcessingResult result,
        CancellationToken cancellationToken)
    {
        _logger.LogInformation(
            "Processing company: {CompanyName}",
            company.Name);

        try
        {
            if (string.IsNullOrWhiteSpace(company.Website))
            {
                company.Status = 5;
                company.UpdatedAt = DateTime.UtcNow;

                result.NoWebsite++;

                await _dbContext.SaveChangesAsync(cancellationToken);
                return;
            }

            var website = company.Website.Trim();

            if (!website.StartsWith(
                    "http://",
                    StringComparison.OrdinalIgnoreCase) &&
                !website.StartsWith(
                    "https://",
                    StringComparison.OrdinalIgnoreCase))
            {
                website = $"https://{website}";
            }

            var searchResult = await _impressumFinder.FindAsync(
                website,
                cancellationToken);

            switch (searchResult.Status)
            {
                case ImpressumSearchStatus.Found:
                    company.ImpressumUrl = searchResult.Url;
                    result.Found++;
                    break;

                case ImpressumSearchStatus.NotFound:
                    company.Status = 1;
                    result.NotFound++;
                    break;

                case ImpressumSearchStatus.Error:
                    company.Status = 4;
                    result.Errors++;
                    break;
            }

            company.UpdatedAt = DateTime.UtcNow;

            await _dbContext.SaveChangesAsync(cancellationToken);
        }
        catch (OperationCanceledException)
            when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "Failed to process company {CompanyName}",
                company.Name);

            company.Status = 4;
            company.UpdatedAt = DateTime.UtcNow;

            result.Errors++;

            await _dbContext.SaveChangesAsync(cancellationToken);
        }
    }
}

public class CompanyProcessingResult
{
    public int Total { get; set; }
    public int Found { get; set; }
    public int NotFound { get; set; }
    public int NoWebsite { get; set; }
    public int Errors { get; set; }
}

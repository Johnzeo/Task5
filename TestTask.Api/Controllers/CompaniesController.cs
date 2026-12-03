
using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;
using TestTask.Infrastructure.Data;
using TestTask.Infrastructure.Services;

namespace TestTask.Api.Controllers;

[ApiController]
[Route("api/[controller]")]
public class CompaniesController : ControllerBase
{
    private readonly ApplicationDbContext _dbContext;
    private readonly CompanyCsvImportService _importService;
    private readonly CompanyProcessingService _processingService;
    private readonly CompanyExtractionService _extractionService;
    private readonly IWebHostEnvironment _environment;

    public CompaniesController(
        ApplicationDbContext dbContext,
        CompanyCsvImportService importService,
        CompanyProcessingService processingService,
        CompanyExtractionService extractionService,
        IWebHostEnvironment environment)
    {
        _dbContext = dbContext;
        _importService = importService;
        _processingService = processingService;
        _extractionService = extractionService;
        _environment = environment;
    }

    [HttpGet]
    public async Task<IActionResult> GetAll(
    [FromQuery] string? status,
    CancellationToken cancellationToken)
    {
        var query = _dbContext.Companies
            .AsNoTracking();

        if (!string.IsNullOrWhiteSpace(status))
        {
            if (string.Equals(status, "null", StringComparison.OrdinalIgnoreCase))
            {
                query = query.Where(c => c.Status == null);
            }
            else if (int.TryParse(status, out var statusValue) &&
                     statusValue >= 0 && statusValue <= 5)
            {
                query = query.Where(c => c.Status == statusValue);
            }
            else
            {
                return BadRequest(new
                {
                    message = "Status must be null or a number from 0 to 5."
                });
            }
        }

        var companies = await query
            .OrderBy(c => c.Name)
            .Select(c => new
            {
                c.Id,
                c.Name,
                c.LegalName,
                c.Website,
                c.Language,
                c.Country,
                c.Postcode,
                c.City,
                c.Street,
                c.HouseNo,
                c.ImpressumUrl,
                c.Status,
                c.CreatedAt,
                c.UpdatedAt
            })
            .ToListAsync(cancellationToken);

        return Ok(companies);
    }


    [HttpGet("{id:guid}")]
    public async Task<IActionResult> GetById(
        Guid id,
        CancellationToken cancellationToken)
    {
        var company = await _dbContext.Companies
            .AsNoTracking()
            .FirstOrDefaultAsync(
                c => c.Id == id,
                cancellationToken);

        if (company == null)
        {
            return NotFound(new
            {
                message = "Company not found."
            });
        }

        return Ok(company);
    }

    [HttpGet("by-name/{name}")]
    public async Task<IActionResult> GetByName(
        string name,
        CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(name))
        {
            return BadRequest(new
            {
                message = "Company name cannot be empty."
            });
        }

        var companies = await _dbContext.Companies
            .AsNoTracking()
            .Where(c => c.Name.ToLower() == name.Trim().ToLower())
            .OrderBy(c => c.Name)
            .ToListAsync(cancellationToken);

        if (companies.Count == 0)
        {
            return NotFound(new
            {
                message = "Company not found."
            });
        }

        return Ok(companies);
    }

    [HttpPost("import")]
    public async Task<IActionResult> Import(
        CancellationToken cancellationToken)
    {
        var filePath = Path.Combine(
            _environment.ContentRootPath,
            "companies.csv");

        try
        {
            var result = await _importService.ImportAsync(
                filePath,
                cancellationToken);

            return Ok(new
            {
                message = "Company import completed.",
                added = result.Added,
                updated = result.Updated,
                total = result.Total
            });
        }
        catch (FileNotFoundException ex)
        {
            return NotFound(new
            {
                message = ex.Message
            });
        }
    }

    [HttpPost("process")]
    public async Task<IActionResult> Process(
        CancellationToken cancellationToken)
    {
        var result = await _processingService.ProcessAsync(
            cancellationToken);

        return Ok(new
        {
            message = "Company processing completed.",
            total = result.Total,
            impressumFound = result.Found,
            impressumNotFound = result.NotFound,
            noWebsite = result.NoWebsite,
            errors = result.Errors
        });
    }

    [HttpPost("extract")]
    public async Task<IActionResult> Extract(
        CancellationToken cancellationToken)
    {
        var result = await _extractionService.ExtractAsync(
            cancellationToken);

        return Ok(new
        {
            message = "Company data extraction completed.",
            total = result.Total,
            success = result.Success,
            addressIncomplete = result.AddressIncomplete,
            parsingFailed = result.ParsingFailed,
            errors = result.Errors
        });
    }
}

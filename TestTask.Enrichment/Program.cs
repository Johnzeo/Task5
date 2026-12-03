
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using TestTask.Infrastructure.Data;
using TestTask.Infrastructure.Services;

var options = ParseArguments(args);

if (options.ShowHelp)
{
    PrintHelp();
    return;
}

var dbHost = GetRequiredEnvironmentVariable("DB_HOST");
var dbPort = Environment.GetEnvironmentVariable("DB_PORT") ?? "5432";
var dbName = GetRequiredEnvironmentVariable("DB_NAME");
var dbUser = GetRequiredEnvironmentVariable("DB_USER");
var dbPassword = GetRequiredEnvironmentVariable("DB_PASSWORD");

var connectionString =
    $"Host={dbHost};Port={dbPort};Database={dbName};Username={dbUser};Password={dbPassword}";

var services = new ServiceCollection();

services.AddLogging(builder =>
{
    builder.AddConsole();
    builder.SetMinimumLevel(LogLevel.Information);
});

services.AddDbContext<ApplicationDbContext>(db =>
    db.UseNpgsql(connectionString));

services.AddScoped<CompanyProcessingService>();
services.AddScoped<CompanyExtractionService>();
services.AddScoped<AddressParserService>();

services.AddHttpClient<DeepSeekService>(client =>
{
    client.Timeout = TimeSpan.FromSeconds(120);
});

services.AddHttpClient<ImpressumFinderService>(client =>
{
    client.Timeout = TimeSpan.FromSeconds(30);
});

services.AddHttpClient<ImpressumContentReader>(client =>
{
    client.Timeout = TimeSpan.FromSeconds(30);
});

await using var provider = services.BuildServiceProvider();
await using var scope = provider.CreateAsyncScope();

var dbContext = scope.ServiceProvider
    .GetRequiredService<ApplicationDbContext>();

var query = dbContext.Companies.AsQueryable();

if (!string.IsNullOrWhiteSpace(options.Company))
{
    query = query.Where(c =>
        c.Name.ToLower() == options.Company.ToLower());
}

if (options.Status.HasValue)
{
    query = query.Where(c => c.Status == options.Status.Value);
}
else if (string.IsNullOrWhiteSpace(options.Company))
{
    query = query.Where(c => c.Status == null || c.Status != 0);
}

query = query.OrderBy(c => c.Id);

if (options.Limit.HasValue)
{
    query = query.Take(options.Limit.Value);
}

var companies = await query.ToListAsync();

Console.WriteLine();
Console.WriteLine($"Найдено компаний: {companies.Count}");

if (companies.Count == 0)
{
    Console.WriteLine("Компании для обработки не найдены.");
    return;
}

var companyIds = companies
    .Select(c => c.Id)
    .ToList();

var processingService = scope.ServiceProvider
    .GetRequiredService<CompanyProcessingService>();

var extractionService = scope.ServiceProvider
    .GetRequiredService<CompanyExtractionService>();

Console.WriteLine();
Console.WriteLine("=== ЭТАП 1. ПОИСК IMPRESSUM ===");

var processingResult = await processingService.ProcessSelectedAsync(
    companyIds);

Console.WriteLine($"Всего: {processingResult.Total}");
Console.WriteLine($"Найдено Impressum: {processingResult.Found}");
Console.WriteLine($"Не найдено: {processingResult.NotFound}");
Console.WriteLine($"Нет сайта: {processingResult.NoWebsite}");
Console.WriteLine($"Ошибок: {processingResult.Errors}");

Console.WriteLine();
Console.WriteLine("=== ЭТАП 2. ИЗВЛЕЧЕНИЕ ДАННЫХ ===");

var extractionResult = await extractionService.ExtractSelectedAsync(
    companyIds);

Console.WriteLine($"Всего: {extractionResult.Total}");
Console.WriteLine($"Успешно: {extractionResult.Success}");
Console.WriteLine($"Неполный адрес: {extractionResult.AddressIncomplete}");
Console.WriteLine($"Ошибка разбора: {extractionResult.ParsingFailed}");
Console.WriteLine($"Ошибок: {extractionResult.Errors}");

Console.WriteLine();
Console.WriteLine("=== ОБРАБОТКА ЗАВЕРШЕНА ===");

static string GetRequiredEnvironmentVariable(string name)
{
    return Environment.GetEnvironmentVariable(name)
        ?? throw new InvalidOperationException(
            $"Не задана переменная окружения {name}.");
}

static void PrintHelp()
{
    Console.WriteLine("""
        TestTask.Enrichment

        Параметры:
          --company "Название"  Выбрать компанию по названию
          --limit N             Ограничить количество компаний
          --status N            Выбрать компании с указанным статусом
          --help                Показать справку

        Примеры:
          dotnet run --project TestTask.Enrichment
          dotnet run --project TestTask.Enrichment -- --limit 5
          dotnet run --project TestTask.Enrichment -- --status 3
          dotnet run --project TestTask.Enrichment -- --company "Test Company GmbH"
        """);
}

static CommandLineOptions ParseArguments(string[] arguments)
{
    var options = new CommandLineOptions();

    for (var i = 0; i < arguments.Length; i++)
    {
        switch (arguments[i].ToLowerInvariant())
        {
            case "--help":
            case "-h":
                options.ShowHelp = true;
                break;

            case "--company":
                options.Company = GetNextValue(arguments, ref i);
                break;

            case "--limit":
                if (!int.TryParse(
                        GetNextValue(arguments, ref i),
                        out var limit) || limit <= 0)
                {
                    throw new ArgumentException(
                        "Параметр --limit должен быть положительным числом.");
                }

                options.Limit = limit;
                break;

            case "--status":
                if (!int.TryParse(
                        GetNextValue(arguments, ref i),
                        out var status) || status is < 0 or > 5)
                {
                    throw new ArgumentException(
                        "Параметр --status должен быть числом от 0 до 5.");
                }

                options.Status = status;
                break;

            default:
                throw new ArgumentException(
                    $"Неизвестный параметр: {arguments[i]}");
        }
    }

    return options;
}

static string GetNextValue(string[] arguments, ref int index)
{
    if (index + 1 >= arguments.Length ||
        arguments[index + 1].StartsWith("--"))
    {
        throw new ArgumentException(
            $"Для параметра {arguments[index]} необходимо указать значение.");
    }

    return arguments[++index];
}

sealed class CommandLineOptions
{
    public string? Company { get; set; }
    public int? Limit { get; set; }
    public int? Status { get; set; }
    public bool ShowHelp { get; set; }
}

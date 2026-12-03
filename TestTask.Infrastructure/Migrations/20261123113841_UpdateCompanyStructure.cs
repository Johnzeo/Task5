
using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace TestTask.Infrastructure.Migrations
{
    
    public partial class UpdateCompanyStructure : Migration
    {
        
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            
            migrationBuilder.DropColumn(
                name: "ErrorMessage",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "ImpressumText",
                table: "companies");

            
            migrationBuilder.RenameColumn(
                name: "LegalInformation",
                table: "companies",
                newName: "RawJson");

            
            migrationBuilder.AlterColumn<string>(
                name: "Website",
                table: "companies",
                type: "character varying(1000)",
                maxLength: 1000,
                nullable: true,
                oldClrType: typeof(string),
                oldType: "character varying(500)",
                oldMaxLength: 500);

            
            migrationBuilder.Sql("""
                UPDATE companies
                SET "UpdatedAt" = "CreatedAt"
                WHERE "UpdatedAt" IS NULL;
                """);

            
            migrationBuilder.AlterColumn<DateTime>(
                name: "UpdatedAt",
                table: "companies",
                type: "timestamp with time zone",
                nullable: false,
                oldClrType: typeof(DateTime),
                oldType: "timestamp with time zone",
                oldNullable: true);

            
            
            migrationBuilder.Sql("""
                ALTER TABLE companies
                ALTER COLUMN "Status" DROP NOT NULL;

                ALTER TABLE companies
                ALTER COLUMN "Status" TYPE integer
                USING CASE
                    WHEN "Status" IS NULL OR "Status" = 'Pending' THEN NULL
                    WHEN "Status" ~ '^[0-5]$' THEN "Status"::integer
                    ELSE NULL
                END;
                """);

            
            migrationBuilder.AddColumn<string>(
                name: "City",
                table: "companies",
                type: "character varying(200)",
                maxLength: 200,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "Country",
                table: "companies",
                type: "character varying(200)",
                maxLength: 200,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "Email",
                table: "companies",
                type: "character varying(300)",
                maxLength: 300,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "Handelsregister",
                table: "companies",
                type: "character varying(500)",
                maxLength: 500,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "HouseNo",
                table: "companies",
                type: "character varying(50)",
                maxLength: 50,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "Language",
                table: "companies",
                type: "character varying(100)",
                maxLength: 100,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "LegalName",
                table: "companies",
                type: "character varying(500)",
                maxLength: 500,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "Phone",
                table: "companies",
                type: "character varying(100)",
                maxLength: 100,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "PostalAddress",
                table: "companies",
                type: "character varying(1000)",
                maxLength: 1000,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "Postcode",
                table: "companies",
                type: "character varying(50)",
                maxLength: 50,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "ResponsiblePerson",
                table: "companies",
                type: "character varying(500)",
                maxLength: 500,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "Street",
                table: "companies",
                type: "character varying(300)",
                maxLength: 300,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "VatNumber",
                table: "companies",
                type: "character varying(200)",
                maxLength: 200,
                nullable: true);
        }

        
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "City",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "Country",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "Email",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "Handelsregister",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "HouseNo",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "Language",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "LegalName",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "Phone",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "PostalAddress",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "Postcode",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "ResponsiblePerson",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "Street",
                table: "companies");

            migrationBuilder.DropColumn(
                name: "VatNumber",
                table: "companies");

            migrationBuilder.RenameColumn(
                name: "RawJson",
                table: "companies",
                newName: "LegalInformation");

            migrationBuilder.AlterColumn<string>(
                name: "Website",
                table: "companies",
                type: "character varying(500)",
                maxLength: 500,
                nullable: false,
                defaultValue: "",
                oldClrType: typeof(string),
                oldType: "character varying(1000)",
                oldMaxLength: 1000,
                oldNullable: true);

            migrationBuilder.AlterColumn<DateTime>(
                name: "UpdatedAt",
                table: "companies",
                type: "timestamp with time zone",
                nullable: true,
                oldClrType: typeof(DateTime),
                oldType: "timestamp with time zone");

            
            migrationBuilder.Sql("""
                ALTER TABLE companies
                ALTER COLUMN "Status" TYPE character varying(50)
                USING CASE
                    WHEN "Status" IS NULL THEN 'Pending'
                    ELSE "Status"::text
                END;

                ALTER TABLE companies
                ALTER COLUMN "Status" SET NOT NULL;
                """);

            migrationBuilder.AddColumn<string>(
                name: "ErrorMessage",
                table: "companies",
                type: "text",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "ImpressumText",
                table: "companies",
                type: "text",
                nullable: true);
        }
    }
}
